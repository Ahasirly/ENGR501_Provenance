"""Stateless, deterministic field-separated token hashing. No IDs or time features."""
import hashlib
import math
import re

KINDS = ('subject', 'file', 'netflow')
BLOCKS = (('path', 128), ('cmd', 128), ('network', 64), ('port', 32))
INPUT_DIM = len(KINDS) + sum(size for _, size in BLOCKS)
MISSING = {'', 'NA', 'N/A', 'null', 'None'}


def tokens(node):
    """Preserve case; lexical tokens only; never consult labels or other windows."""
    kind = node['node_type']
    result = {}
    for field in ('path', 'cmd'):
        if (field == 'path' and kind in ('subject', 'file')) or (field == 'cmd' and kind == 'subject'):
            value = node.get(field, '') or ''
            parts = re.findall(r'[A-Za-z0-9_.:-]+', value) if value not in MISSING else []
            result[field] = sorted(set(parts)) or ['<missing>']
    if kind == 'netflow':
        # Remote endpoint only: local address is almost constant, local port ephemeral.
        addr = node.get('dst_addr', '') or ''
        result['network'] = [addr if addr not in MISSING else '<missing>']
        port = node.get('dst_port', '') or ''
        result['port'] = [port if port not in MISSING | {'0'} else '<missing>']
    return result


def encode(node):
    vector = [0.0] * INPUT_DIM
    vector[KINDS.index(node['node_type'])] = 1.0
    fields = tokens(node)
    offset = len(KINDS)
    for field, size in BLOCKS:
        for token in fields.get(field, []):
            bucket = int.from_bytes(hashlib.sha256((field + '\0' + token).encode()).digest()[:8], 'big') % size
            vector[offset + bucket] += 1.0
        norm = math.sqrt(sum(v * v for v in vector[offset:offset + size]))
        if norm:
            vector[offset:offset + size] = [v / norm for v in vector[offset:offset + size]]
        offset += size
    return vector
