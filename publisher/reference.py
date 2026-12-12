"""Standalone adaptation of the adjacent-read idea. Memory-only example, no map data."""
from io import BytesIO
from itertools import product

def coalesce(spans, budget):
    """Translate (offset, length) requests into bounded reads and slice boundaries.

    Callers handle zero or oversized spans, reorderings, cache hits and file changes
    separately. Keep the sequence from one immutable file. Do not fetch a gap.
    """
    group = []
    start = end = 0
    for pos, size in spans:
        if pos < 0 or not 0 < size <= budget:
            raise ValueError("Check offsets and send large reads separately")
        if group and (pos != end or pos+size-start > budget):
            yield start, end-start, group
            group = []
        if not group:
            start = pos
        end = pos+size
        group.append((pos-start,end-start))
    if group:
        yield start, end-start, group

def fetch(source, spans, budget):
    for offset, size, slices in coalesce(spans,budget):
        source.seek(offset)
        block = source.read(size)
        if len(block)!=size:
            raise EOFError("Short read")
        for a,b in slices:
            yield block[a:b]

def demo():
    data = bytes(range(64))
    cases = 0
    for n in range(5):
        for req in product([(0,2),(2,2),(4,1),(3,4),(9,2),(11,4)], repeat=n):
            for limit in (4,6,16):
                grouped = list(coalesce(req,limit))
                if (len(grouped)>len(req) or sum(s for _,s,_ in grouped) != sum(s for _,s in req)
                        or any(size>limit for _,size,_ in grouped)):
                    raise ValueError("Read budget changed")
                if list(fetch(BytesIO(data),req,limit)) != [data[o:o+s] for o,s in req]:
                    raise ValueError("Result changed")
                cases += 1
    try:
        list(fetch(BytesIO(data), [(63,2)],4))
    except EOFError:
        pass
    else:
        raise ValueError("Missing short read exception")
    return cases

if __name__=="__main__":
    print(demo(), "synthetic sequences checked, plus truncated input")
