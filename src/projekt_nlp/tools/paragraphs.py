"""Split the text of a resolution into units (§ and ustęp), dropping page headers and attachments."""

import re
from dataclasses import dataclass

# A new § starts a line, has a dot after the number and may carry an ustęp: "§ 16.1. Dla terenu".
PARAGRAPH = re.compile(r"^§\s*(\d+)([a-z]?)\s*\.\s*(?:(\d+)([a-z]?)\s*\.\s*(?:\.\s*)?)?(.*)$")
USTEP = re.compile(r"^(\d+)\.\s+\S")
CHAPTER = re.compile(r"^Rozdział\s+\d+\.?\s*(.*)$", re.IGNORECASE)
PAGE_MARKER = re.compile(r"^[–—-]\s*(\d+)\s*[–—-]$")
# The signature of the council's chairman, attachments and the statement of reasons follow the
# last §; they are not regulations (the attachments often hold the drawing's legend as garbage).
TAIL = re.compile(
    r"^((Wice)?przewodnicz\w+\s+Rady\s+m\.\s?st\.\s+Warszawy|Załącznik|Uzasadnienie)\b", re.IGNORECASE
)
# Case-sensitive: the journal's table of contents lists the same resolutions as "uchwała nr ...".
RESOLUTION = re.compile(r"^UCHWAŁA\s+(?:Nr|NR)\s+(\S+)")

# Page header: journal title, "Warszawa, dnia ...", "Poz. N" and the signature stamp. The extractor
# reorders it, so it is consumed as a block that may contain the page number "– N –".
HEADER_START = re.compile(r"^(Dziennik\s+Urz.dowy|Województwa\s+Mazowieckiego)\b", re.IGNORECASE)
HEADER_PART = re.compile(
    r"^(Dziennik\s+Urz.dowy.*|Województwa\s+Mazowieckiego.*|Warszawa, dnia .*|Poz\.\s*\d+|_{5,})$",
    re.IGNORECASE,
)
SIGNATURE = re.compile(r"^(Elektronicznie\s+)?podpisany\s+przez:?$", re.IGNORECASE)


@dataclass(frozen=True)
class Unit:
    paragraf: str  # "16", "17a"
    ustep: str | None  # "26"; None for text outside any ustęp
    strona: int
    naglowek: str | None  # chapter heading, e.g. "Rozdział 2. Przeznaczenie terenu"
    tekst: str


@dataclass(frozen=True)
class _Line:
    text: str
    page: int


def _clean(text: str) -> list[_Line]:
    """Drop page headers and blank lines, remembering the page of every remaining line."""
    raw = [line.strip() for line in text.splitlines()]
    out: list[_Line] = []
    page = 1
    i = 0
    while i < len(raw):
        line = raw[i]
        if HEADER_START.match(line):
            i += 1
            while i < len(raw):
                nxt = raw[i]
                if (m := PAGE_MARKER.match(nxt)) is not None:
                    page = int(m.group(1))
                elif SIGNATURE.match(nxt):
                    i += 2  # name and date follow, in either order
                elif not (nxt == "" or HEADER_PART.match(nxt)):
                    break
                i += 1
            continue
        if (m := PAGE_MARKER.match(line)) is not None:
            page = int(m.group(1))
        elif line:
            out.append(_Line(line, page))
        i += 1
    return out


def _select_resolution(lines: list[_Line], plan: str) -> list[_Line]:
    """A file may hold several resolutions (a whole journal issue): keep the one numbered `plan`."""
    wanted = re.sub(r"\s+", "", plan)
    start = next(
        (
            i
            for i, line in enumerate(lines)
            if (m := RESOLUTION.match(line.text)) and re.sub(r"\s+", "", m.group(1)) == wanted
        ),
        None,
    )
    if start is None:
        raise ValueError(f"resolution {plan} not found in the text")
    end = next((i for i in range(start + 1, len(lines)) if RESOLUTION.match(lines[i].text)), len(lines))
    return lines[start:end]


def _chapter(lines: list[_Line], i: int, title: str) -> tuple[str, int]:
    """Heading text and the number of lines it occupies ("Rozdział 2." plus a title on the next lines)."""
    parts = [title] if title else []
    used = 1
    while used < 3 and i + used < len(lines):
        nxt = lines[i + used].text
        if nxt.startswith("§") or nxt[0].isdigit():
            break
        parts.append(nxt)
        used += 1
    label = " ".join(lines[i].text.split()[:2])
    return re.sub(r"(\w)- (\w)", r"\1\2", f"{label} {' '.join(parts)}").strip(), used


def parse_paragraphs(text: str, plan: str | None = None) -> list[Unit]:
    """Split a resolution into units.

    `plan` (e.g. "XXVI/504/2011") picks one resolution when the text contains several.
    A line starts a new § only if its number follows the previous one, so references
    like "§ 6." that wrapping put at the start of a line are not taken for paragraphs.
    """
    lines = _clean(text)
    if plan is not None:
        lines = _select_resolution(lines, plan)

    # Pass 1: § headings, chapter headings and the end of the regulations.
    starts: list[tuple[int, str, str | None, str]] = []  # line, paragraf, ustep, rest of the line
    chapters: dict[int, str] = {}  # line -> heading
    skip: set[int] = set()  # lines taken by chapter headings
    last_number, last_suffix = 0, ""
    end = len(lines)
    for i, line in enumerate(lines):
        if i in skip:
            continue
        if starts and TAIL.match(line.text):
            end = i
            break
        if (m := CHAPTER.match(line.text)) is not None:
            chapters[i], used = _chapter(lines, i, m.group(1).strip())
            skip.update(range(i, i + used))
            continue
        if (m := PARAGRAPH.match(line.text)) is None:
            continue
        number, suffix = int(m.group(1)), m.group(2)
        follows = number == last_number + 1 and not suffix
        lettered = number == last_number and suffix > last_suffix and number > 0
        if follows or lettered:
            last_number, last_suffix = number, suffix
            ustep = m.group(3) + m.group(4) if m.group(3) else None
            starts.append((i, f"{number}{suffix}", ustep, m.group(5).strip()))

    # Pass 2: cut every § into ustępy.
    units: list[Unit] = []
    bounds = [s[0] for s in starts] + [end]
    for n, (first, paragraf, ustep, rest) in enumerate(starts):
        heading = next((chapters[j] for j in sorted(chapters, reverse=True) if j < first), None)
        body = [(rest, lines[first].page)] if rest else []
        body += [(lines[j].text, lines[j].page) for j in range(first + 1, bounds[n + 1]) if j not in skip]

        current, page, buffer = ustep, lines[first].page, []
        next_ustep = int(ustep) + 1 if ustep and ustep.isdigit() else 1
        for line, line_page in body:
            m = USTEP.match(line)
            if m is not None and int(m.group(1)) == next_ustep:
                if buffer:
                    units.append(Unit(paragraf, current, page, heading, "\n".join(buffer)))
                current, page, buffer = m.group(1), line_page, [line]
                next_ustep += 1
            else:
                buffer.append(line)
        if buffer:
            units.append(Unit(paragraf, current, page, heading, "\n".join(buffer)))
    return units


def main() -> None:
    """Manual check: list the units of a case, or print the full text of one §."""
    import argparse

    from projekt_nlp.dataset import load_case

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("case_id", help='e.g. "125276__8214143"')
    parser.add_argument("--par", help="print the full text of this § (e.g. 16 or 17a)")
    args = parser.parse_args()

    case = load_case(args.case_id)
    units = parse_paragraphs(case.text, case.plan)
    if args.par:
        for u in (u for u in units if u.paragraf == args.par):
            print(f"--- § {u.paragraf} ust. {u.ustep or '-'} (s. {u.strona}) [{u.naglowek}]\n{u.tekst}")
        return
    print(f"{case.case_id}  {case.plan}  {len(units)} units, {len({u.paragraf for u in units})} §")
    for u in units:
        preview = u.tekst.replace("\n", " ")[:70]
        print(f"§ {u.paragraf:<4} ust. {u.ustep or '-':<4} s. {u.strona:<6} {preview}")


if __name__ == "__main__":
    main()
