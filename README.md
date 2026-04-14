# Solar Fleet Underperformance Monitor

An end-to-end proof-of-concept tool that ingests inverter-level solar generation data, models expected output per asset using a peer-comparison baseline, and surfaces underperforming inverters for operations review.

## Problem

A commercial solar operator running hundreds or thousands of inverters cannot manually inspect each asset every day. The operations question is simple but hard to answer at scale: **"Which inverters are quietly underperforming right now, and by how much?"**

Underperformance can come from soiling, shading, inverter faults, string failures, or wiring issues — and every day a site produces below expectation is lost revenue and a potential SLA breach.

This project builds a minimal version of that monitoring workflow: ingest the data, define what "expected" looks like, flag deviations, and put it in front of an operator.

## Dataset

**Source:** [Solar Power Generation Data (Kaggle)](https://www.kaggle.com/datasets/anikannal/solar-power-generation-data)

Two solar plants in India, 34 days of 15-minute interval readings, covering 44 inverters total plus weather sensor data.

## Results

After running the pipeline on the full 34-day dataset:

- Ingested ~138,000 generation records and ~6,400 weather records in under 30 seconds.
- Flagged consistent underperformance on a small number of inverters in both plants — visible as flat lines in the drill-down view while peer inverters ramp normally through the day.
- Fleet-wide daylight-hour flag rate averaged around 3–5% on typical days, spiking on days with partial cloud cover that affected only one side of a plant (a known limitation of peer comparison on spatially distributed plants).
