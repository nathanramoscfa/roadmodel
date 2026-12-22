"""Shared, deterministic challenge forms. Neither model identity nor results affect a question."""

from __future__ import annotations

import hashlib
import io
import random
from collections import defaultdict
from dataclasses import dataclass

from measure_long_context import SIZES, WORDS, Probe
from PIL import Image, ImageDraw, ImageFont

VERSION = "progressive-v1"
LEVELS = range(1, 5)
FORMS = (1, 2)


def generator(kind: str, level: int, form: int) -> random.Random:
    if level not in LEVELS or form not in FORMS:
        raise ValueError("Unknown level or form")
    return random.Random(f"{VERSION}/{kind}/{level}/{form}")  # noqa: S311 - reproducible test data


def log_form(level: int, form: int, size: int) -> Probe:
    """Four link chains, then four chains with conflicting updates at every step."""
    if size not in SIZES:
        raise ValueError("Unsupported log length")
    rng = generator(f"log/{size}", level, form)
    names = [f"{a} {b}" for a in WORDS for b in WORDS]
    rng.shuffle(names)
    n = (size - 210) // 6
    # Each chain visits distinct depths. Earlier updates lead to dead ends.
    slots = [list(range(i * n // 8, (i + 1) * n // 8)) for i in range(8)]
    for bucket in slots:
        rng.shuffle(bucket)
    records: dict[int, tuple[str, str]] = {}
    queries, answers = [], []
    hops = level + 2
    for i in range(8):
        chain = [names.pop() for _ in range(hops + 1)]
        queries.append(chain[0])
        answers.append(chain[-1])
        for j, key in enumerate(chain[:-1]):
            depth = (i + 3 * j) % 8
            indices = [slots[depth].pop()]
            if i >= 4:
                extra = rng.sample([d for d in range(8) if d != depth], level + 2)
                indices.extend(slots[d].pop() for d in extra)
            for k in indices:
                records[k] = (key, chain[j + 1] if k == max(indices) else names.pop())
    for k in range(n):
        if k not in records:
            records[k] = names.pop(), names.pop()
    lines = "\n".join(" = ".join(records[k]) for k in range(n))
    rule = (
        f"For each key, follow exactly {hops} links. At every step use the LAST "
        "entry for the current key, then use its value as the next key. "
        f"Return the value after link {hops}."
    )
    prompt = (
        f"Each log entry maps a two-word key to a two-word value. {rule}\n"
        f"{lines}\nEnd of log. {rule}\nKeys in order: {', '.join(queries)}.\n"
        'Return only a JSON array of eight two-word strings in order. Use "unknown" if unsure.'
    )
    return Probe("chains", size, prompt, tuple(answers), form=form)


@dataclass(frozen=True)
class Board:
    """All data needed to reconstruct the visible questions independently."""

    series: list[list[int]]
    cells: list[list[int]]
    following: list[int]
    codes: list[int]
    moves: list[int]
    starts: list[int]
    cols: int


def board(level: int, form: int) -> Board:
    rng = generator("board", level, form)
    series = [rng.sample(range(1, 11), 3 + level) for _ in range(5 + level)]
    cycle = rng.sample(range(5 + level), 5 + level)
    following = [cycle[(cycle.index(i) + 1) % len(cycle)] for i in range(len(cycle))]
    pool = rng.sample(range(100, 1000), len(cycle) * 5)
    cells = [pool[i : i + 5] for i in range(0, len(pool), 5)]
    cols, rows = 6 + level, 4 + level
    codes = rng.sample(range(10, 100), rows * cols)
    neighbors: dict[int, list[int]] = defaultdict(list)
    for i in range(len(codes)):
        for j in (i - 1, i + 1, i - cols, i + cols):
            if 0 <= j < len(codes) and abs(i // cols - j // cols) + abs(i % cols - j % cols) == 1:
                neighbors[i].append(j)
        rng.shuffle(neighbors[i])
    moves = [ns[0] for ns in neighbors.values()]
    occupied: set[int] = set()
    starts = []

    def walk(path: list[int]) -> list[int]:
        if len(path) == level + 2:
            return path
        for j in neighbors[path[-1]]:
            if j not in path and j not in occupied:
                candidate = walk([*path, j])
                if candidate:
                    return candidate
        return []

    for i in rng.sample(range(len(codes)), len(codes)):
        if i in occupied:
            continue
        path = walk([i])
        if path:
            starts.append(i)
            occupied.update(path)
            for src, dest in zip(path[:-1], path[1:], strict=True):
                moves[src] = dest
        if len(starts) == 4:
            break
    if len(starts) != 4:
        raise ValueError("Need four independent routes")
    return Board(series, cells, following, codes, moves, starts, cols)


def render(b: Board) -> bytes:
    image = Image.new("RGB", (1120, 1680), "white")
    draw = ImageDraw.Draw(image)
    ink = "#12323f"
    teal = "#006857"
    font = ImageFont.load_default(size=25)
    small = ImageFont.load_default(size=20)

    def text(x: float, y: float, s: object, color: str = ink) -> None:
        draw.text((x, y), str(s), fill=color, font=font, anchor="mm")

    for y, title in [(0, "Weekly readings"), (535, "Register"), (1080, "Route map")]:
        draw.rectangle((0, y, 1120, y + 49), fill=ink)
        text(560, y + 24, title, "white")
    colors = ["#245db4", "#8d2691", "#007963", "#b73a21", "#896300", "#2a3846", "#6b5916"]
    for v in range(1, 11):
        y = 492 - 45 * (v - 1)
        text(43, y, v)
        draw.line((76, y, 1090, y), fill="#d6e2e2", width=2)
    for w, values in enumerate(b.series):
        x = 110 + round(w * 940 / (len(b.series) - 1))
        text(x, 519, f"W{w + 1}")
        for j, height in enumerate(values):
            y = 492 - 45 * (height - 1)
            draw.ellipse((x - 19, y - 19, x + 19, y + 19), fill=colors[j])
            text(x, y, chr(65 + j), "white")
    grid: list[list[int | str]] = [["Row", "Next", "A", "B", "C", "D", "E"]]
    grid.extend([[k + 1, b.following[k] + 1, *r] for k, r in enumerate(b.cells)])
    for i, row in enumerate(grid):
        top = 592 + i * 480 // (len(b.cells) + 1)
        bottom = 592 + (i + 1) * 480 // (len(b.cells) + 1)
        draw.rectangle(
            (20, top, 1100, bottom), fill="#cfe2e3" if not i else "#edf4f4" if i % 2 else "white"
        )
        for j, cell in enumerate(row):
            text(96 + j * 154, (top + bottom) // 2, cell, teal if j == 1 else ink)
    for k, code in enumerate(b.codes):
        i, j = divmod(k, b.cols)
        x0, y0 = 16 + j * 1088 // b.cols, 1140 + i * 524 // (b.cols - 2)
        x1, y1 = 16 + (j + 1) * 1088 // b.cols, 1140 + (i + 1) * 524 // (b.cols - 2)
        draw.rectangle(
            (x0 + 2, y0 + 2, x1 - 2, y1 - 2), fill="#edf4f4" if (i + j) % 2 else "#dceceb"
        )
        x, y = (x0 + x1) // 2, (y0 + y1) // 2
        draw.text((x, y - 15), str(code), font=small, fill=ink, anchor="mm")
        y += 12
        r, c = divmod(b.moves[k], b.cols)
        dx, dy = c - j, r - i
        draw.line((x - 12 * dx, y - 12 * dy, x + 10 * dx, y + 10 * dy), fill=teal, width=4)
        draw.polygon(
            [
                (x + 14 * dx, y + 14 * dy),
                (x + 2 * dx + 9 * dy, y + 2 * dy + 9 * dx),
                (x + 2 * dx - 9 * dy, y + 2 * dy - 9 * dx),
            ],
            fill=teal,
        )
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def visual_form(level: int, form: int) -> Probe:
    rng = generator("questions", level, form)
    b = board(level, form)
    questions = []
    answers = []
    for w in rng.sample(range(len(b.series)), 4):
        values = b.series[w]
        order = sorted(range(len(values)), key=values.__getitem__)
        index = rng.randrange(level, len(order))
        other = rng.choice([k for k in range(len(b.series)) if k != w])
        questions.append(
            f"At W{w + 1}, start on {chr(65 + order[index])} and move down {level} "
            f"occupied markers in that column. What is that marker letter's value at W{other + 1}?"
        )
        answers.append(b.series[other][order[index - level]])
    for row in rng.sample(range(len(b.cells)), 4):
        col = rng.randrange(5)
        questions.append(
            f"Start at row {row + 1}. Follow Next {level + 1} times. Read column {chr(65 + col)}."
        )
        for _ in range(level + 1):
            row = b.following[row]
        answers.append(b.cells[row][col])
    for pos in b.starts:
        questions.append(
            f"Start at {b.codes[pos]}. Follow {level + 1} arrows, one cell per arrow. Give the final number."
        )
        for _ in range(level + 1):
            pos = b.moves[pos]
        answers.append(b.codes[pos])
    prompt = (
        "Use the top chart for questions 1-4, the middle register for 5-8 and the "
        "bottom map for 9-12. Exclude the starting position from the step count.\n"
        + "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
        + "\nReturn only one flat JSON array of 12 integers in order. Use -1 if unknown."
    )
    return Probe("board", 0, prompt, tuple(map(str, answers)), render(b), form)


def forms(kind: str, level: int) -> list[Probe]:
    if kind == "vision":
        return [visual_form(level, f) for f in FORMS]
    if kind == "long":
        return [log_form(level, f, n) for f in FORMS for n in SIZES]
    raise ValueError("Unknown benchmark")


def fingerprint(cases: list[Probe]) -> str:
    digest = hashlib.sha256()
    for case in cases:
        for part in [case.prompt.encode(), "\n".join(case.answers).encode(), case.image or b""]:
            digest.update(hashlib.sha256(part).digest())
    return digest.hexdigest()
