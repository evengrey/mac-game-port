#!/usr/bin/env python3
"""Convert D3D11-only Unity shaders in asset files/bundles to Metal.

For every Shader object, each D3D11 vertex/fragment subprogram is:
  1. given back the RDEF chunk Unity stripped (rebuilt from Unity's parameter data),
  2. translated DXBC -> MSL with HLSLcc (the translator Unity itself uses for Metal),
  3. re-serialized as a Unity Metal subprogram plus a Metal parameter entry.
The shader's platform data is then switched from D3D11 (4) to Metal (14).

"""
import hashlib
import json
import os
import subprocess
import sys
import collections

import lz4.block
import UnityPy

from . import metal, serialized, rdef as R, unityblob as U

D3D11, METAL = 4, 14
STAGE_TYPES = {"progVertex": ({15, 16}, metal.METAL_VS), "progFragment": ({17, 18}, metal.METAL_FS)}
OTHER_STAGES = ("progGeometry", "progHull", "progDomain", "progRayTracing")
SEGMENT_LIMIT = 1 << 20

EMPTY_COMMON = {k: [] for k in ("m_VectorParams", "m_MatrixParams", "m_TextureParams", "m_BufferParams",
                                "m_ConstantBuffers", "m_ConstantBufferBindings", "m_UAVParams", "m_Samplers")}


def blob_entries(t, pi):
    blob = bytes(t["compressedBlob"])
    offsets, sizes, lengths = (t[k][pi] for k in ("offsets", "compressedLengths", "decompressedLengths"))
    if not len(offsets) == len(sizes) == len(lengths) or sum(lengths) > 256 << 20:
        raise ValueError("Invalid or oversized shader segment table")
    segs = []
    for o, c, d in zip(offsets, sizes, lengths):
        if o < 0 or c <= 0 or o + c > len(blob) or not 0 < d <= 256 << 20:
            raise ValueError("Invalid shader segment bounds")
        segment = lz4.block.decompress(blob[o:o + c], uncompressed_size=d)
        if len(segment) != d:
            raise ValueError("Unexpected shader segment length")
        segs.append(segment)
    return U.entries(segs)


class Job:
    __slots__ = ("key", "dxbc_path", "metal_path", "json_path", "ok")


class Converter:
    def __init__(self, work, translator):
        self.work, self.translator = work, translator
        self.jobs = {}
        self.stats = collections.Counter()
        os.makedirs(work, exist_ok=True)

    def job_for(self, fixed_dxbc):
        key = hashlib.sha1(fixed_dxbc).hexdigest()
        if key not in self.jobs:
            j = Job()
            j.key = key
            j.dxbc_path = os.path.join(self.work, key + ".dxbc")
            j.metal_path = os.path.join(self.work, key + ".metal")
            j.json_path = os.path.join(self.work, key + ".json")
            j.ok = os.path.exists(j.metal_path) and os.path.exists(j.json_path)
            if not j.ok:
                tmp = "%s.%d" % (j.dxbc_path, os.getpid())
                with open(tmp, "wb") as f:
                    f.write(fixed_dxbc)
                os.replace(tmp, j.dxbc_path)
            self.jobs[key] = j
        return self.jobs[key]

    def plan_shader(self, t):
        """Phase 1: work out every subprogram's translation job. Returns a plan or None."""
        if D3D11 not in t["platforms"]:
            return None
        pi = t["platforms"].index(D3D11)
        entries = blob_entries(t, pi)
        plan = []
        removed = set()
        for si, ss in enumerate(t["m_ParsedForm"]["m_SubShaders"]):
            stages = sorted({st for p in ss["m_Passes"] for st in OTHER_STAGES
                             if p.get(st) and any(p[st]["m_PlayerSubPrograms"])})
            if stages:
                removed.add(si)
                passes = ", ".join(f"{i} {p.get('m_Name', '')}".strip() for i, p in enumerate(ss["m_Passes"]))
                self.stats[f"Warning: {t['m_ParsedForm']['m_Name']} removed subshader {si}, passes [{passes}] "
                           f"({', '.join(stages)}) — effect may render incorrectly or disappear"] += 1
                continue
            for pj, p in enumerate(ss["m_Passes"]):
                names = {i: n for n, i in p["m_NameIndices"]}
                for stage, (d3d_types, mtype) in STAGE_TYPES.items():
                    prog = p[stage]
                    common = R.params_from_common(prog["m_CommonParameters"], names)
                    for li, lst in enumerate(prog["m_PlayerSubPrograms"]):
                        for k, sub in enumerate(lst):
                            if sub["m_GpuProgramType"] not in d3d_types:
                                raise ValueError(f"Unsupported {stage} program type {sub['m_GpuProgramType']}")
                            pidx = prog["m_ParameterBlobIndices"][li][k]
                            if not (0 <= pidx < len(entries) and 0 <= sub["m_BlobIndex"] < len(entries)):
                                raise ValueError("Invalid shader blob index")
                            d3d_prog = U.parse_program(entries[sub["m_BlobIndex"]])
                            params = R.merge(common, U.parse_params(entries[pidx]))
                            dx = d3d_prog["code"][d3d_prog["code"].find(b"DXBC"):]
                            major, minor, ptype, chunks = R.dxbc_info(dx)
                            fixed = R.with_rdef(dx, R.build_rdef(params, major, minor, ptype,
                                                                  R.typed_uavs(chunks, params)))
                            plan.append((si, pj, stage, li, sub, mtype, d3d_prog, params, chunks,
                                         self.job_for(fixed)))
        if removed and not plan:
            raise ValueError("No supported programs remain in " + t["m_ParsedForm"]["m_Name"])
        return plan, removed

    def run_jobs(self):
        """Phase 2: translate all pending jobs in one batch process (restarting after crashes)."""
        pending = [j for j in self.jobs.values() if not j.ok]
        while pending:
            proc = subprocess.Popen([self.translator, "--batch"], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            pid = os.getpid()
            lines = "".join("%s\t%s.%d\t%s.%d\n" % (j.dxbc_path, j.metal_path, pid, j.json_path, pid) for j in pending)
            out, _ = proc.communicate(lines)
            done = 0
            for line in out.splitlines():
                status, n = line.split()
                j = pending[int(n)]
                j.ok = status == "ok"
                if j.ok:  # publish atomically; other workers may share the cache
                    os.replace("%s.%d" % (j.metal_path, pid), j.metal_path)
                    os.replace("%s.%d" % (j.json_path, pid), j.json_path)
                done = int(n) + 1
            if done < len(pending):  # translator crashed on pending[done]
                pending[done].ok = False
                self.stats["translator crash"] += 1
                pending = pending[done + 1:]
            else:
                pending = []

    def build_shader(self, t, plan):
        """Phase 3: replace D3D11 platform data with Metal subprograms."""
        out_entries, cache = [], {}
        plan, removed = plan

        def add(entry):
            if entry not in cache:
                cache[entry] = len(out_entries)
                out_entries.append(entry)
            return cache[entry]

        new_lists = {}
        for (si, pj, stage, li, sub, mtype, d3d_prog, params, chunks, job) in plan:
            key = (si, pj, stage)
            if key not in new_lists:
                stage_obj = t["m_ParsedForm"]["m_SubShaders"][si]["m_Passes"][pj][stage]
                new_lists[key] = ([[] for _ in stage_obj["m_PlayerSubPrograms"]],
                                  [[] for _ in stage_obj["m_PlayerSubPrograms"]])
            if not job.ok:
                self.stats["variant dropped (translate failed: %s)" % t["m_ParsedForm"]["m_Name"]] += 1
                continue
            try:
                with open(job.metal_path) as source:
                    msl = source.read()
                with open(job.json_path) as reflection:
                    refl = json.load(reflection)
                chans = metal.map_channels(d3d_prog["channels"], chunks, refl)
                prog_e = metal.program_entry(mtype, d3d_prog, msl, chans)
                param_e = metal.param_entry(msl, refl, params)
            except Exception as e:  # noqa: BLE001 - report and drop the variant
                self.stats["variant dropped (%s)" % type(e).__name__] += 1
                if self.stats["variant dropped (%s)" % type(e).__name__] <= 3:
                    print("  drop:", e, file=sys.stderr)
                continue
            subs, pidx = new_lists[key]
            subs[li].append({"m_BlobIndex": add(prog_e), "m_KeywordIndices": sub["m_KeywordIndices"],
                             "m_ShaderRequirements": sub["m_ShaderRequirements"], "m_GpuProgramType": mtype})
            pidx[li].append(add(param_e))
            self.stats["variant converted"] += 1

        for ss in t["m_ParsedForm"]["m_SubShaders"]:
            for p in ss["m_Passes"]:
                p["m_Platforms"] = [METAL if x == D3D11 else x for x in p["m_Platforms"]]
        for si, ss in enumerate(t["m_ParsedForm"]["m_SubShaders"]):
            for pj, p in enumerate(ss["m_Passes"]):
                for stage in tuple(STAGE_TYPES) + OTHER_STAGES:
                    prog = p.get(stage)
                    if not prog:
                        continue
                    n = len(prog["m_PlayerSubPrograms"])
                    subs, pidx = new_lists.get((si, pj, stage), ([[] for _ in range(n)], [[] for _ in range(n)]))
                    prog["m_PlayerSubPrograms"] = subs
                    prog["m_ParameterBlobIndices"] = pidx
                    prog["m_CommonParameters"] = dict(EMPTY_COMMON)

        if removed:
            t["m_ParsedForm"]["m_SubShaders"] = [ss for si, ss in enumerate(t["m_ParsedForm"]["m_SubShaders"]) if si not in removed]

        # Pack into segments, entries never straddle segments.
        segs, cur, table = [], bytearray(), []
        hdr = 4 + 12 * len(out_entries)
        cur_base = hdr
        for e in out_entries:
            if len(cur) and cur_base + len(cur) + len(e) > SEGMENT_LIMIT:
                segs.append(bytes(cur)); cur = bytearray(); cur_base = 0
            table.append((cur_base + len(cur), len(e), len(segs)))
            cur += e
        segs.append(bytes(cur))
        head = bytearray(U.struct.pack("<I", len(out_entries)))
        for off, ln, sg in table:
            head += U.struct.pack("<III", off, ln, sg)
        segs[0] = bytes(head) + segs[0]

        blob, offs, clens, dlens = bytearray(), [], [], []
        for s in segs:
            c = lz4.block.compress(s, mode="high_compression", compression=12, store_size=False)
            offs.append(len(blob)); clens.append(len(c)); dlens.append(len(s))
            blob += c
        pi = t["platforms"].index(D3D11)
        t["platforms"] = [METAL]
        t["offsets"] = [offs]
        t["compressedLengths"] = [clens]
        t["decompressedLengths"] = [dlens]
        t["stageCounts"] = [t["stageCounts"][pi]]
        t["compressedBlob"] = bytes(blob)
        return t


def convert_file(src, work, translator, version):
    """Convert every D3D11 shader in one bundle or serialized file; returns stats."""
    conv = Converter(work, translator)
    with open(src, "rb") as stream:
        raw = stream.read()
    is_bundle = raw.startswith(b"UnityFS\0")
    if src.suffix.lower() == ".bundle" and not is_bundle:
        raise ValueError("Expected UnityFS bundle")
    if is_bundle:
        serialized.check_bundle(raw)
    else:
        serialized._header(raw)
    env = UnityPy.load(raw)
    if not env.assets or (is_bundle and not hasattr(env.file, "save")):
        raise ValueError("Unknown Unity asset layout")
    plans = []
    for o in env.objects:
        if o.type.name not in ("Shader", "ComputeShader"):
            continue
        sf = o.assets_file
        if sf.header.version != 22 or sf.unity_version != version:
            raise ValueError(f"Unsupported shader layout {sf.unity_version} format {sf.header.version}, "
                             f"expected {version} format 22")
        t = o.read_typetree()
        if o.type.name == "ComputeShader":
            conv.stats[f"Warning: unchanged compute shader {t['m_Name']} ({src.name} #{o.path_id}) "
                       "— kernels may fail on Metal"] += 1
            continue
        if t["platforms"] and t["platforms"] != [D3D11]:
            raise ValueError("Expected D3D11-only shader platforms")
        if not t["platforms"]:
            conv.stats[f"Warning: unchanged shader {t['m_ParsedForm']['m_Name']} — no platform, may not draw"] += 1
            continue
        plan = conv.plan_shader(t)
        if plan is not None:
            plans.append((o, t, plan))
    if not plans:
        return conv.stats
    conv.stats["per-file translation jobs"] = len(conv.jobs)
    conv.run_jobs()
    conv.stats["programs failed"] = sum(1 for j in conv.jobs.values() if not j.ok)

    patches = []
    for o, t, plan in plans:
        t = conv.build_shader(t, plan)
        conv.stats["shaders"] += 1
        old_start, old_size = o.byte_start, o.byte_size
        new_data = o.save_typetree(t)  # get_raw_data() would re-read the original bytes
        if not is_bundle:
            sf = o.assets_file
            patches.append((o.path_id, o.type_id, old_start - sf.header.data_offset, old_size, new_data))
    if conv.stats["programs failed"] or any(k.startswith("variant dropped") for k in conv.stats):
        raise ValueError(f"Shader conversion failed: {conv.stats}")
    if is_bundle:
        data = env.file.save(packer="lz4")
    else:
        data = serialized.patch_objects(raw, patches)
    with open(src, "wb") as f:
        f.write(data)
    return conv.stats
