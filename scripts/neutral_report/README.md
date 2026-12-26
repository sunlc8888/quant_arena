# Generator of the neutral report

This folder builds the report of the challenge `crypto_neutral_v1`. The generator reads
the results. It does not change a file of the platform or a result.

## How to build the report

```bash
scripts/neutral_report/build.sh v2
```

This command writes `reports/neutral_final_report_v2.html`, the file that the repository
keeps. Without the argument, the script writes the first format of the report to
`reports/neutral_final_report.html`. The repository does not keep that file.

The script writes the report again. It uses a temporary folder for the files between
the steps, and it removes that folder at the end.

## The steps of the build

1. `make_neutral.py` joins the parts into one script.
2. That script reads the results and writes the page of version 2.
3. `build_v3_neutral.py` adds the format of version 3 and writes the report.

## The parts

The parts are not complete scripts. Each part uses names that an earlier part defines.
Do not run a part by itself.

| File | Content |
| --- | --- |
| `build_report.py` | The base: the loader of the runs, the charts, the tables of a run, and the styles. |
| `final_analysis.py` | The analysis of the first round, and the labels that the report shows. |
| `round2.py` | The analysis of the second round and the comparison of the two rounds. |
| `final_page.py` | More styles and scripts of the page. |
| `page_funcs.py` | The tables and charts of the totals, the tiers, and the notes. |
| `page_text.py` | The text of the page, in the order of the CTA report. |
| `summaries/summary_*.json` | The logic summary of each of the 33 strategies. |
| `summaries/notes.json` | The note in the detail of a run, for five runs. |

## Rules for a change

- Change the parts, then build. Do not change the HTML file by hand.
- The text gets its numbers from the data. Put a new number into the text as a
  variable, not as a fixed value.
- The table of the score rules reads the limits from `arena/judge/scoring.py`. The
  build stops if the points of a run do not agree with these limits.
- The labels that the report shows are in `final_analysis.py` (`ACCEPTED`,
  `REAL_EFFORT`, `REVIEWED`). The platform record keeps its labels.
