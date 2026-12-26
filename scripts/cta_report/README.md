# Generator of the CTA report

This folder builds `reports/cta_final_report_v3.html`, the report of the challenge
`crypto_cta_v1`. The generator reads the results. It does not change a file of the
platform or a result.

## How to build the report

```bash
scripts/cta_report/build.sh
```

The script writes the report again. It uses a temporary folder for the files between
the steps, and it removes that folder at the end. To write to a different file, give
the path as the first argument.

## The steps of the build

1. `make_cta.py` joins the parts into one script.
2. That script reads the results. It writes the base page and a file with the facts
   of the page.
3. `build_v3.py` adds the format of version 3 and writes the report.

## The parts

The parts are not complete scripts. Each part uses names that an earlier part defines.
Do not run a part by itself.

| File | Content |
| --- | --- |
| `build_report.py` | The base: the loader of the runs, the charts, the tables of a run, and the styles. |
| `final_analysis.py` | The analysis of the first round, the labels that the report shows, and the list of the retakes. |
| `round2.py` | The analysis of the second round and the comparison of the two rounds. |
| `final_page.py` | More styles and scripts of the page. |
| `page_v2_body.py` | The tables and charts of the totals, the tiers, and the text of the page. |
| `build_v3.py` | The format of version 3: the head of the page, the sort, the filters, and the scripts. |
| `summaries/summary_*.json` | The logic summary of each strategy. |
| `summaries/notes.json` | The note in the detail of a run, for the runs that have one. |

## Rules for a change

- Change the parts, then build. Do not change the HTML file by hand.
- The text gets its numbers from the data. Put a new number into the text as a
  variable, not as a fixed value.
- A new run needs an entry in `BRIEF` (`final_analysis.py`) and a summary in
  `summaries/`. The build stops if an entry is missing.
- `page_v2_body.py` has checks for the facts that the text of the first round names.
  If a check stops the build, change the text, then change the check.
- The labels that the report shows are in `final_analysis.py` (`ACCEPTED`). The runs
  of a later day are in `RETAKE`. The platform record keeps its labels.

## The older reports

`reports/cta_final_report.html` and `reports/cta_final_report_v2.html` are older
versions. This generator does not write them. They show the results of 2026-12-25,
before the two retakes of 2026-12-26.
