# Generator of the neutral report

This folder builds `reports/neutral_final_report_v2.html`, the report of the challenge
`crypto_neutral_v1`. The generator reads the results. It does not change a file of the
platform or a result.

## How to build the report

```bash
scripts/neutral_report/build.sh
```

The script writes the report again. It uses a temporary folder for the files between
the steps, and it removes that folder at the end. To write to a different file, give
the path as the first argument.

## The steps of the build

1. `make_neutral.py` joins the parts into one script.
2. That script reads the results. It writes the base page and its KPI file.
3. `build_v3_neutral.py` adds the format of the CTA report, version 3.
4. `build_v2_polish.py` adds the print styles and the last format changes. It writes
   the report.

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
| `build_v3_neutral.py` | The format of the CTA report, version 3: the head of the page, the sort, the filters, and the scripts. |
| `build_v2_polish.py` | The print styles, the search of the appendix, and the last format changes. |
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
