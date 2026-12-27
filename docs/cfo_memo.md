# CFO memo: Zippto Night Owl (midnight to 4 AM)

**To:** CFO  |  **Data:** 16 weeks of orders, 8 weeks since launch (28 Sep to 22 Nov), cleaned delivered orders, IST

## Decision

**Do not scale nights as they run today. Restore the INR 25 night delivery fee for everyone now, keep night service in Bengaluru and Mumbai only, and pause it in Gurugram and Hyderabad.** On the last 8 weeks' numbers that moves night contribution from **-INR 632k to about +INR 69k** (a swing of roughly INR 0.7M per 8 weeks). You were right that nights lose money; Growth is right that customers like them, but the free-delivery test shows the liking does not pay for the waiver.

## Three pieces of evidence

1. **Nights lose INR 21.5 per order; days make INR 97.2.** A night order earns INR 114 net revenue and costs INR 58 rider + INR 7 packaging, a healthy +INR 49 before fixed costs. The 16 night stores cost INR 2.06M for 56 nights (INR 2,300 each per night, empty nights included), which is INR 70 per order and flips it negative: **-INR 632k in total**. Break-even is about 2,080 night orders per store; Bengaluru (2,518) and Mumbai (2,243) clear it at the INR 25 fee, Gurugram (1,310) and Hyderabad (1,265, **-INR 52 per order, the worst**) do not.
2. **Free delivery does not pay for itself, and its lift is fading.** Randomised on 42,000 users (checks pass): night orders per user **0.747 vs 0.650, +14.9% (95% CI +10.0% to +19.8%)**, but conversion is unchanged (21.5% vs 21.2%, not significant) and basket is flat (INR 475 vs 475). The weekly lift falls from **+37% in week 9 to about 0% in week 16**: a novelty effect. Margin per assigned user is **INR 12.5 lower (CI -14.2 to -10.8)**. It would need +66% more orders to break even.
3. **No evidence of a "habit" that spills into the day.** The 85.7% night repeat rate describes who chooses nights, not a causal habit: night customers order the same number of day orders as everyone else (3.44 vs 3.44; diff-in-diff -0.05, CI -0.11 to +0.01), and free delivery did not raise day orders (+0.03, not significant). Night volume is flat to falling (3,946 orders in week 9, 3,538 in week 16); our forecast is about 3,500 per week, 13,900 over the next four weeks (80% interval 13,500 to 14,300).

## Risks and what would change the call

- **Assumption risk.** The scenario assumes order volume stays at the control group's rate once the fee returns (observed over 8 weeks, not guaranteed). **Mumbai is break-even (-INR 6k)**: a small drop tips it negative, so review it after 4 weeks.
- **Cost allocation.** The INR 2,300 per night store cost is from the cost sheet and is charged in full. If night stores share fixed costs with day operations, the true incremental cost is lower and Gurugram and Hyderabad look better. Finance should confirm before closing anything permanently.
- **Quality watch.** Night refunds are 2.72% of GMV vs 1.81% by day (not in the cost sheet margin; including them, night is about -INR 34 per order). On-time is better at night (80% vs 67%), so service is not the problem.
- **Strategic value we cannot measure in 8 weeks.** Retention or brand effects beyond day orders may exist. Keep Bengaluru and Mumbai as the learning bed and keep a small holdout.
- **Data risk.** The cleaning removed 3,702 duplicate rows and 917 test orders and converted 102,224 UTC timestamps to IST. Without the UTC fix, 19% of night orders would be missed. All 12 headline answers were re-computed independently from the raw files.

*Reproduce:* `python src/run_pipeline.py && python src/experiment.py && python src/bonus.py`. Full evidence in `docs/report.pdf`; live numbers in the dashboard.
