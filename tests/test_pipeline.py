import copy
import importlib.util
import json
import math
import tempfile
import unittest
from pathlib import Path

from engr501.data import Dataset, OPERATIONS, read_csv
from engr501.features import encode, INPUT_DIM, tokens
from engr501.metrics import binary_metrics, threshold_from_benign
from helpers import fixture, rehash, write_csv


class FeaturesTests(unittest.TestCase):
    def test_no_identity_time_or_ephemeral_port_features(self):
        node = dict(node_type='netflow', dst_addr='1.2.3.4', dst_port='80', src_port='12345')
        changed = dict(node, node_uuid='different', timestamp='future', src_port='54321', src_addr='different')
        self.assertEqual(encode(node), encode(changed))
        self.assertEqual(len(encode(node)), INPUT_DIM)

    def test_normalization_missing_and_field_separation(self):
        node = dict(node_type='subject', path='/usr/bin/demo', cmd='demo --safe safe')
        self.assertEqual(tokens(node)['cmd'], ['--safe', 'demo', 'safe'])
        x = encode(node)
        self.assertAlmostEqual(sum(v*v for v in x[3:131]), 1)
        self.assertAlmostEqual(sum(v*v for v in x[131:259]), 1)
        self.assertEqual(tokens(dict(node_type='netflow', dst_addr='NA', dst_port='0')),
                         {'network': ['<missing>'], 'port': ['<missing>']})
        self.assertEqual(encode(node), encode(node))


class DataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = fixture(self.tmp.name)

    def test_counts_split_local_indices_and_no_label_read(self):
        (self.root / 'labels.csv').unlink()
        data = Dataset(self.root)
        train = list(data.iter_split('train'))
        self.assertEqual(len(train), 2)
        self.assertEqual(sum(w.event_count for w in train), 10)
        self.assertTrue(all(max(s, d) < len(w.nodes) for w in train for s, d, _, _ in w.edges))
        self.assertEqual(len(list(data.iter_split('test'))), 1)

    def test_checksum_failure(self):
        data = Dataset(self.root)
        relative = f"events/{data.windows[0]['window_id']}.csv"
        with (self.root / relative).open('a') as handle:
            handle.write('corruption\n')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            list(data.iter_split('train'))

    def test_temporal_split_rejected_even_with_valid_checksum(self):
        path = self.root / 'windows.csv'
        windows = read_csv(path)
        windows[0]['split'] = 'test'
        write_csv(path, windows[0].keys(), windows)
        rehash(self.root, 'windows.csv')
        with self.assertRaisesRegex(ValueError, 'calendar split'):
            Dataset(self.root)

    def test_event_outside_window_rejected(self):
        data = Dataset(self.root)
        relative = f"events/{data.windows[0]['window_id']}.csv"
        events = read_csv(self.root / relative)
        events[0]['timestamp'] = data.windows[0]['t_end']
        write_csv(self.root / relative, events[0].keys(), events)
        rehash(self.root, relative)
        with self.assertRaisesRegex(ValueError, 'outside'):
            list(Dataset(self.root).iter_split('train'))


class MetricTests(unittest.TestCase):
    def test_known_metrics(self):
        result = binary_metrics([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.1], 0.75)
        self.assertEqual(result['precision'], 0.5)
        self.assertEqual(result['recall'], 0.5)
        self.assertEqual(result['f1'], 0.5)
        self.assertAlmostEqual(result['pr_auc'], (1 + 2/3) / 2)

    def test_ties_use_groups(self):
        self.assertEqual(binary_metrics([1, 0, 1, 0], [1, 1, 1, 1], 0)['pr_auc'], 0.5)
        self.assertEqual(binary_metrics([0, 1], [1, 1], 0)['pr_auc'], 0.5)

    def test_calibration_ties_and_no_positive_population(self):
        threshold = threshold_from_benign([2, 2, 2], .99)
        result = binary_metrics([0, 0], [2, 2], threshold)
        self.assertEqual(result['fp'], 0)
        self.assertIsNone(result['pr_auc'])
        self.assertIsNone(result['recall'])
        with self.assertRaises(ValueError):
            threshold_from_benign([math.nan])


@unittest.skipUnless(importlib.util.find_spec('torch'), 'PyTorch not installed; run these in the coursework env')
class ModelTests(unittest.TestCase):
    def setUp(self):
        import torch
        torch.manual_seed(7)
        torch.set_num_threads(1)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Dataset(fixture(self.tmp.name))

    def test_only_graphsage_uses_connectivity_and_labels_are_not_graph_inputs(self):
        import torch
        from engr501.models import EventModel, tensors
        window = next(self.data.iter_split('train'))
        x, adjacency, edges = tensors(window)
        empty = torch.sparse_coo_tensor(torch.empty(2, 0, dtype=torch.long), torch.empty(0), adjacency.shape).coalesce()
        mlp = EventModel('mlp', INPUT_DIM, 8, len(OPERATIONS))
        sage = EventModel('graphsage', INPUT_DIM, 8, len(OPERATIONS))
        self.assertTrue(torch.equal(mlp.embed(x, adjacency), mlp.embed(x, empty)))
        self.assertFalse(torch.allclose(sage.embed(x, adjacency), sage.embed(x, empty)))
        changed = copy.deepcopy(window)
        changed.edges = [(s, d, (op+1) % len(OPERATIONS), count * 99) for s, d, op, count in window.edges]
        _, changed_adjacency, _ = tensors(changed)
        self.assertTrue(torch.equal(adjacency.to_dense(), changed_adjacency.to_dense()))
        self.assertTrue(torch.allclose(adjacency.to_dense().sum(1), torch.ones(len(x))))

    def test_finite_gradients_and_checkpoint_round_trip(self):
        import torch
        from engr501.models import EventModel, tensors
        window = next(self.data.iter_split('train'))
        x, adjacency, edges = tensors(window)
        for architecture in ('mlp', 'graphsage'):
            model = EventModel(architecture, INPUT_DIM, 8, len(OPERATIONS))
            h = model.embed(x, adjacency)
            logits = model.predict(h)
            source_loss = torch.nn.functional.cross_entropy(logits[edges[:, 0]], edges[:, 2], reduction='none')
            dest_loss = torch.nn.functional.cross_entropy(logits[edges[:, 1]], edges[:, 2], reduction='none')
            loss = ((source_loss + dest_loss) * 0.5 * edges[:, 3]).sum() / window.event_count
            loss.backward()
            self.assertTrue(all(p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters()))
            path = Path(self.tmp.name) / f'{architecture}.pt'
            torch.save(model.state_dict(), path)
            reloaded = EventModel(architecture, INPUT_DIM, 8, len(OPERATIONS))
            reloaded.load_state_dict(torch.load(path, weights_only=True))
            self.assertTrue(torch.equal(logits, reloaded.predict(reloaded.embed(x, adjacency))))

    def test_multiplicity_weighted_loss_and_node_max_scores(self):
        import torch
        from engr501.models import EventModel, tensors
        from engr501.experiment import pass_split
        model = EventModel('mlp', INPUT_DIM, 8, len(OPERATIONS))
        stats, scores = pass_split(model, self.data, 'val', {'edge_batch_size': 1}, collect_scores=True)
        window = next(self.data.iter_split('val'))
        x, adjacency, edges = tensors(window)
        with torch.no_grad():
            logits = model.predict(model.embed(x, adjacency))
            source_losses = torch.nn.functional.cross_entropy(logits[edges[:, 0]], edges[:, 2], reduction='none')
            destination_losses = torch.nn.functional.cross_entropy(logits[edges[:, 1]], edges[:, 2], reduction='none')
        expected = ((source_losses + destination_losses) * 0.5 * edges[:, 3]).sum().item() / window.event_count
        self.assertAlmostEqual(stats['loss'], expected, places=5)
        for i, uuid in enumerate(window.uuids):
            incident = [source_losses[j].item() for j, e in enumerate(window.edges) if e[0] == i]
            incident += [destination_losses[j].item() for j, e in enumerate(window.edges) if e[1] == i]
            self.assertAlmostEqual(scores[uuid], max(incident), places=5)
