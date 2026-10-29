"""Two two-layer node encoders and one identical incident-operation prediction head."""
import torch
from torch import nn


class MLPLayer(nn.Module):
    def __init__(self, input_dim, output_dim):
        super().__init__()
        self.linear = nn.Linear(input_dim, output_dim)

    def forward(self, x, adjacency):
        return self.linear(x).relu()


class SAGELayer(nn.Module):
    def __init__(self, input_dim, output_dim):
        super().__init__()
        self.self_linear = nn.Linear(input_dim, output_dim)
        self.neighbor_linear = nn.Linear(input_dim, output_dim, bias=False)

    def forward(self, x, adjacency):
        neighbor_mean = torch.sparse.mm(adjacency, x)
        return (self.self_linear(x) + self.neighbor_linear(neighbor_mean)).relu()


class EventModel(nn.Module):
    def __init__(self, architecture, input_dim, hidden_dim, n_operations):
        super().__init__()
        if architecture not in ('mlp', 'graphsage'):
            raise ValueError(architecture)
        self.architecture = architecture
        layer = MLPLayer if architecture == 'mlp' else SAGELayer
        self.encoder = nn.ModuleList([layer(input_dim, hidden_dim), layer(hidden_dim, hidden_dim)])
        self.decoder = nn.Sequential(nn.Linear(hidden_dim, hidden_dim), nn.ReLU(),
                                     nn.Linear(hidden_dim, n_operations))

    def embed(self, x, adjacency):
        for layer in self.encoder:
            x = layer(x, adjacency)
        return x

    def predict(self, embeddings):
        return self.decoder(embeddings)


def tensors(window, device='cpu', with_graph=True):
    from .features import encode
    x = torch.tensor([encode(n) for n in window.nodes], dtype=torch.float32, device=device)
    edges = torch.tensor(window.edges, dtype=torch.long, device=device)
    # Binary undirected adjacency; multiplicities and operations are NOT GNN inputs.
    pairs = sorted({(a, b) for s, d, _, _ in window.edges if s != d for a, b in ((s, d), (d, s))}) if with_graph else []
    if pairs:
        ij = torch.tensor(pairs, dtype=torch.long, device=device).T.contiguous()
        degree = torch.bincount(ij[0], minlength=len(x)).float()
        values = degree[ij[0]].reciprocal()
    else:
        ij = torch.empty((2, 0), dtype=torch.long, device=device)
        values = torch.empty(0, device=device)
    adjacency = torch.sparse_coo_tensor(ij, values, (len(x), len(x)), device=device).coalesce()
    return x, adjacency, edges
