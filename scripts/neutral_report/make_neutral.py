"""Join the parts of the neutral report into one script: rules, first round, second round, totals, then the details.

Usage: make_neutral.py <output script>

The parts are not complete scripts. Each part uses names that an earlier part defines.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTPUT = Path(sys.argv[1])


def part(name: str) -> str:
    return (HERE / name).read_text(encoding="utf-8")


source = part("build_report.py")


def swap(old: str, new: str) -> None:
    global source
    assert source.count(old) == 1, (source.count(old), old[:80])
    source = source.replace(old, new)


# The details of a run are folded. The link in a table opens them.
swap("""f'<section class="run" id="run-{rank}"><h2>{rank}. {esc(display_name(run))}</h2>'""",
     """f'<details class="run" id="run-{rank}"><summary><b>{rank}. {esc(display_name(run))}</b><span>{number(m["score"]["total"]):.2f} 分，{esc(BRIEF[run["name"]][0])}</span></summary>'""")
swap("""{figure}</div>{monthly_table(run)}</section>'""", """{figure}</div>{monthly_table(run)}</details>'""")
swap("sections = []\n", part("final_analysis.py") + "\nsections = []\n")
swap("""f"<th>{SEGMENT_NAMES[s]}</th>" for s in SEGMENTS""", """f"<th>{SEGMENT_NAMES[s][:3]}</th>" for s in SEGMENTS""")
swap("""("标签", " ".join(run.get("labels") or [])),""", """("标签", " ".join(run.get("labels") or []).replace("🚨 越界嫌疑", "🚨 越界")),""")
swap("def display_name(run: dict) -> str:", 'runs2 = [run for run in runs if run.get("run") == 2]\nruns = [run for run in runs if run.get("run") != 2]\n\n\ndef display_name(run: dict) -> str:')
head, rest = source.split('page = f"""<!DOCTYPE html>', 1)
_, tail = rest.split('OUTPUT.parent.mkdir', 1)
final_page = part("final_page.py")
marker = "top = [display_name(run) for run in runs[:4]]"
assert final_page.count(marker) == 1
source = (head + part("round2.py") + "\n" + final_page.split(marker, 1)[0] + "\n"
          + part("page_funcs.py") + "\n" + part("page_text.py") + "\nOUTPUT.parent.mkdir" + tail)
OUTPUT.write_text(source, encoding="utf-8")
