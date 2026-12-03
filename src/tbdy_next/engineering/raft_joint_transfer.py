"""Qualify Fig. 8.3 moment transfer at the physical column-to-mat joint."""
from hashlib import sha256
from math import fsum, isclose
import re
from struct import iter_unpack, pack, unpack_from
import zlib

from ..column_engine.native_archive import finite
from .analysis_archive import _archive_bytes


def _original_file(packet, manifest, suffix, limit):
    compressed = _archive_bytes(packet["files"][suffix], limit+1_000_000)
    reader = zlib.decompressobj()
    raw = reader.decompress(compressed,limit+1)
    expected, = [v for k,v in manifest.items() if k.endswith("."+suffix)]
    if len(raw)>limit or not reader.eof or reader.unused_data or sha256(raw).hexdigest()!=expected:
        raise ValueError("Original solver file identity or length differs for "+suffix)
    return raw


def original_joint_dofs(packet, manifest):
    schema = _original_file(packet,manifest,"Y_",128_000_000)
    names = {}
    for match in re.finditer(re.escape(pack("<i",11001)),schema):
        at = match.start()
        if at+24 > len(schema):
            continue
        _,_,i,j,ordinal,length = unpack_from("<6i",schema,at)
        end = at+24+2*length
        if i!=1 or j!=1 or ordinal<1 or not 0<length<256 or schema[end:end+5]!=b"\x01\x03\0\0\0":
            continue
        name = schema[at+24:end].decode("utf-16le")
        if name in names:
            raise ValueError("Duplicate native solver point name")
        names[name] = (ordinal,unpack_from("<3d",schema,end+5))
    out = _original_file(packet,manifest,"OUT",16_000_000).decode("latin1")
    _, marker, tail = out.partition("D I S P L A C E M E N T   D E G R E E S   O F   F R E E D O M")
    if not marker:
        return None
    table = tail.split("  CONSTRAINTS ")[0]
    ranges = {}
    for line in table.splitlines():
        ids = line[:20].split()
        if len(ids) not in (1,3) or (len(ids)==3 and ids[1]!="TO") or len(line)<44:
            continue
        if ids[0] in names and ids[-1] in names:
            ranges.setdefault((ids[0],ids[-1]),[]).append([line[i] for i in (23,27,31,35,39,43)])
    constrained = {d for pair in iter_unpack("<2i",_original_file(packet,manifest,"K_E",16_000_000)) for d in pair}
    raw = _original_file(packet,manifest,"K_G",32_000_000)
    offset = 0
    while offset<len(raw):
        slave,count = unpack_from("<2i",raw,offset)
        offset += 8
        if count<=0 or offset+12*count>len(raw):
            raise ValueError("Invalid native constraint equation")
        constrained.add(slave)
        for master,weight in iter_unpack("<id",raw[offset:offset+12*count]):
            if weight:
                constrained.add(master)
        offset += 12*count
    return names,ranges,constrained


def transfer_basis(node, xyz, observed, native, joint):
    """Return a named missing input unless all other rotational action paths vanish."""
    if not observed or not native:
        return "Aynı adıma ait düğüm dönmeleri ve yay uç momentleri"
    names,ranges,constrained = native
    ids=observed.get("range") or []
    if len(ids)!=2:
        return "Özgün çözümde düğüm kimliği ve serbestlikleri"
    first,last = ids
    flags = ranges.get((first,last),[])
    if node not in names or first not in names or last not in names:
        return "Özgün çözümde düğüm kimliği ve serbestlikleri"
    ordinal, coords = names[node]
    if (not names[first][0]<=ordinal<=names[last][0] or any(abs(a-b)>.0001 for a,b in zip(coords,xyz))
            or len(flags)!=1 or flags[0][3:5]!=["A","A"]
            or any(10*ordinal+i in constrained for i in (4,5))):
        return "Kısıtlı dönmelere ait işaretli momentler ve plak moment toplamı"
    if set(observed.get("cases") or {})!=set(joint["cases"]):
        return "Aynı dayanım adımının tüm bileşen yük vakaları"
    for case,actions in observed["cases"].items():
        ends = actions.get("spring_ends") or {}
        vectors = [actions.get(k) for k in ("joint","point_spring","restraint")]+list(ends.values())
        if not ends or any(not v or len(v)!=6 for v in vectors):
            return "Düğüm, mesnet ve yay uçlarının altı işaretli bileşeni"
        if any(any(abs(finite(v[i],"joint moment"))>1e-8 for i in (3,4)) for v in vectors):
            return "Kolon dışındaki düğüm ve yay momentlerinin plağa aktarımı"
        if not isclose(-fsum(finite(v[2],"spring end") for v in ends.values()),joint["cases"][case][1],
                       rel_tol=1e-9,abs_tol=1e-8):
            return "Düğümdeki bütün zemin yayı uçları"
    return None
