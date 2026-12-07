#!/usr/bin/env python3
"""Focused analysis for one frame in a Unity Profiler .data capture."""

import argparse
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unity_profiler_parser import UnityProfilerParser


OVERLAP_NOISE_MARKERS = {
    "Marker_4294967295",  # Unity's unnamed thread-root sentinel
    "Semaphore.WaitForSignal",  # idle worker lifetime, not active work
    "Idle",  # worker idle interval, not active work
}


@dataclass
class SampleNode:
    index: int
    sample: object
    depth: int
    parent: Optional[int]
    children: List[int] = field(default_factory=list)
    self_ns: float = 0.0


def configure_console_output():
    """Preserve process success when the active Windows code page lacks a glyph."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def thread_label(thread):
    return thread.thread_name or thread.group_name or f"Thread {thread.thread_id}"


def find_main_thread(frame):
    for thread in frame.threads:
        if thread.thread_name == "" and thread.group_name == "":
            return thread
        if "Main Thread" in thread.thread_name or thread.group_name == "Main Thread":
            return thread
    return frame.threads[0] if frame.threads else None


def build_nodes(samples):
    """Rebuild parent/child links from Unity's preorder samples."""
    nodes = []
    stack = []  # [node_index, remaining_direct_children]

    for index, sample in enumerate(samples):
        while stack and stack[-1][1] == 0:
            stack.pop()

        parent = stack[-1][0] if stack else None
        node = SampleNode(index=index, sample=sample, depth=len(stack), parent=parent)
        nodes.append(node)

        if parent is not None:
            nodes[parent].children.append(index)
            stack[-1][1] -= 1

        if sample.child_count > 0:
            stack.append([index, sample.child_count])

    for node in nodes:
        child_ns = sum(nodes[child].sample.duration_ns for child in node.children)
        node.self_ns = max(float(node.sample.duration_ns) - child_ns, 0.0)

    return nodes


def resolve_frame(frames, value, mode):
    if mode == "sequence":
        if value < 1 or value > len(frames):
            raise ValueError(f"capture sequence must be in 1..{len(frames)}")
        return value - 1, frames[value - 1]

    field_name = "frame_index" if mode == "frame-index" else "real_frame"
    for sequence, frame in enumerate(frames):
        if getattr(frame, field_name) == value:
            return sequence, frame
    raise ValueError(f"no frame has {field_name}={value}")


def marker_matches(name, query):
    return query.casefold() in name.casefold()


def select_thread(frame, thread_query=None):
    if thread_query:
        matches = [t for t in frame.threads if marker_matches(thread_label(t), thread_query)]
        if not matches:
            raise ValueError(f'no thread matches "{thread_query}"')
        return matches[0]
    return find_main_thread(frame)


def marker_stats(nodes, query):
    matches = [node for node in nodes if marker_matches(node.sample.marker_name, query)]
    return {
        "nodes": matches,
        "calls": len(matches),
        "inclusive_ns": sum(float(node.sample.duration_ns) for node in matches),
        "self_ns": sum(node.self_ns for node in matches),
        "max_ns": max((float(node.sample.duration_ns) for node in matches), default=0.0),
    }


def aggregate_nodes(nodes):
    totals = defaultdict(lambda: {"calls": 0, "inclusive_ns": 0.0, "self_ns": 0.0, "max_ns": 0.0})
    for node in nodes:
        item = totals[node.sample.marker_name]
        duration = float(node.sample.duration_ns)
        item["calls"] += 1
        item["inclusive_ns"] += duration
        item["self_ns"] += node.self_ns
        item["max_ns"] = max(item["max_ns"], duration)
    return totals


def merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return merged


def interval_overlap_ns(start, end, intervals):
    return sum(max(0.0, min(end, right) - max(start, left)) for left, right in intervals)


def find_cross_thread_overlaps(frame, target_thread, target_nodes):
    intervals = merge_intervals([
        (float(node.sample.start_time_ns),
         float(node.sample.start_time_ns) + float(node.sample.duration_ns))
        for node in target_nodes
    ])
    overlaps = []
    for thread in frame.threads:
        if thread is target_thread:
            continue
        by_marker = defaultdict(lambda: {"calls": 0, "overlap_ns": 0.0, "max_ns": 0.0})
        for sample in thread.samples:
            if sample.marker_name in OVERLAP_NOISE_MARKERS:
                continue
            start = float(sample.start_time_ns)
            end = start + float(sample.duration_ns)
            overlap = interval_overlap_ns(start, end, intervals)
            if overlap <= 0:
                continue
            item = by_marker[sample.marker_name]
            item["calls"] += 1
            item["overlap_ns"] += overlap
            item["max_ns"] = max(item["max_ns"], overlap)
        for marker_name, values in by_marker.items():
            overlaps.append((thread_label(thread), marker_name, values))
    overlaps.sort(key=lambda row: row[2]["overlap_ns"], reverse=True)
    return intervals, overlaps


def format_ms(value_ns):
    return value_ns / 1_000_000.0


def append_frame_summary(lines, frame, sequence):
    stats = frame.stats
    lines.extend([
        "=" * 96,
        "Focused Unity Profiler Frame Analysis",
        "=" * 96,
        f"Capture sequence (1-based): {sequence + 1}",
        f"frame_index / real_frame: {frame.frame_index} / {frame.real_frame}",
        f"CPU / GPU: {frame.total_cpu_us / 1000.0:.3f} / {frame.total_gpu_us / 1000.0:.3f} ms",
        f"DrawCalls / Batches / SetPass: {stats.draw_calls} / {stats.batches} / {stats.set_pass_calls}",
        f"Triangles / Vertices: {stats.triangles:,} / {stats.vertices:,}",
        f"GC Alloc: {stats.mem_gc_alloc_bytes:,} bytes",
        "",
    ])


def append_hotspots(lines, thread, nodes, top_count, min_ms):
    lines.append(f"Top markers on {thread_label(thread)} (aggregated; inclusive and computed self time)")
    lines.append("-" * 96)
    rows = aggregate_nodes(nodes)
    ranked = sorted(rows.items(), key=lambda item: item[1]["self_ns"], reverse=True)
    emitted = 0
    for name, values in ranked:
        if format_ms(values["inclusive_ns"]) < min_ms and format_ms(values["self_ns"]) < min_ms:
            continue
        lines.append(
            f"{format_ms(values['self_ns']):9.3f} self  "
            f"{format_ms(values['inclusive_ns']):9.3f} incl  "
            f"{values['calls']:5d} calls  {name}"
        )
        emitted += 1
        if emitted >= top_count:
            break
    lines.append("")


def append_marker_detail(lines, frame, target_thread, nodes, marker_query, top_count):
    stats = marker_stats(nodes, marker_query)
    if not stats["nodes"]:
        lines.append(f'Marker "{marker_query}" was not found on {thread_label(target_thread)}.')
        lines.append("")
        return False

    exact_names = sorted({node.sample.marker_name for node in stats["nodes"]})
    lines.extend([
        f'Marker focus: "{marker_query}" on {thread_label(target_thread)}',
        "-" * 96,
        f"Matched markers: {', '.join(exact_names)}",
        f"Calls: {stats['calls']}",
        f"Inclusive / self / max: {format_ms(stats['inclusive_ns']):.3f} / "
        f"{format_ms(stats['self_ns']):.3f} / {format_ms(stats['max_ns']):.3f} ms",
        "",
        "Direct children of matched marker(s)",
    ])

    child_nodes = []
    for node in stats["nodes"]:
        child_nodes.extend(nodes[child] for child in node.children)
    child_rows = aggregate_nodes(child_nodes)
    for name, values in sorted(child_rows.items(), key=lambda item: item[1]["inclusive_ns"], reverse=True)[:top_count]:
        lines.append(
            f"{format_ms(values['inclusive_ns']):9.3f} incl  "
            f"{format_ms(values['self_ns']):9.3f} self  "
            f"{values['calls']:5d} calls  {name}"
        )
    if not child_rows:
        lines.append("(no direct children)")
    lines.append("")

    intervals, overlaps = find_cross_thread_overlaps(frame, target_thread, stats["nodes"])
    covered_ns = sum(end - start for start, end in intervals)
    lines.extend([
        f"Cross-thread marker overlap during focused interval(s): {format_ms(covered_ns):.3f} ms",
        "Nested markers may describe the same wall-clock interval; compare rows, do not sum them.",
        "Unnamed thread roots and generic worker-idle markers are omitted.",
    ])
    for other_thread, name, values in overlaps[:top_count]:
        lines.append(
            f"{format_ms(values['overlap_ns']):9.3f} overlap  "
            f"{values['calls']:5d} calls  [{other_thread}] {name}"
        )
    if not overlaps:
        lines.append("(no overlapping samples on other threads)")
    lines.append("")
    return True


def append_neighbor_comparison(lines, frames, sequence, marker_query, thread_query, neighbors):
    lines.append(f"Neighbor comparison for marker \"{marker_query}\"")
    lines.append("-" * 96)
    lines.append("Sequence  Index/Real       CPU ms   GPU ms  Batches  Calls   Inclusive ms   Self ms")
    start = max(0, sequence - neighbors)
    end = min(len(frames), sequence + neighbors + 1)
    for seq in range(start, end):
        frame = frames[seq]
        try:
            thread = select_thread(frame, thread_query)
        except ValueError:
            thread = None
        stats = marker_stats(build_nodes(thread.samples), marker_query) if thread else {
            "calls": 0, "inclusive_ns": 0.0, "self_ns": 0.0
        }
        lines.append(
            f"{seq + 1:8d}  {frame.frame_index:5d}/{frame.real_frame:<5d}  "
            f"{frame.total_cpu_us / 1000.0:8.3f} {frame.total_gpu_us / 1000.0:8.3f} "
            f"{frame.stats.batches:8d} {stats['calls']:6d} "
            f"{format_ms(stats['inclusive_ns']):14.3f} {format_ms(stats['self_ns']):9.3f}"
        )
    lines.append("")


def analyze_frame(args):
    configure_console_output()
    parser = UnityProfilerParser(args.data_file)
    parser.parse()
    if not parser.frames:
        raise RuntimeError("no frames parsed")

    sequence, frame = resolve_frame(parser.frames, args.frame, args.frame_mode)
    target_thread = select_thread(frame, args.thread)
    if target_thread is None:
        raise RuntimeError("target frame has no thread samples")

    nodes = build_nodes(target_thread.samples)
    lines = []
    append_frame_summary(lines, frame, sequence)
    append_hotspots(lines, target_thread, nodes, args.top, args.min_ms)

    if args.marker:
        found = append_marker_detail(lines, frame, target_thread, nodes, args.marker, args.top)
        if found:
            append_neighbor_comparison(
                lines, parser.frames, sequence, args.marker, args.thread, args.neighbors
            )

    report = "\n".join(lines)
    output_file = args.output or f"{args.data_file}.frame_{sequence + 1}_analysis.txt"
    with open(output_file, "w", encoding="utf-8") as handle:
        handle.write(report)
    print(report)
    print(f"\nReport saved to: {output_file}")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_file", help="Unity Profiler .data file")
    parser.add_argument("--frame", required=True, type=int, help="frame value in the selected mode")
    parser.add_argument(
        "--frame-mode", choices=("sequence", "frame-index", "real-frame"), default="sequence",
        help="sequence is the 1-based position shown in the capture (default)",
    )
    parser.add_argument("--marker", help="case-insensitive marker name substring to focus on")
    parser.add_argument("--thread", help="case-insensitive thread name substring (default: Main Thread)")
    parser.add_argument("--neighbors", type=int, default=1, help="neighbor frames on each side")
    parser.add_argument("--top", type=int, default=25, help="maximum rows per ranked section")
    parser.add_argument("--min-ms", type=float, default=0.05, help="minimum hotspot duration")
    parser.add_argument("--output", help="output report path")
    return parser.parse_args(argv)


def main():
    args = parse_args()
    if not os.path.isfile(args.data_file):
        print(f"Error: File not found: {args.data_file}", file=sys.stderr)
        return 2
    try:
        return analyze_frame(args)
    except (RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
