---
name: components-handpick
description: Select and time THC talking-head charts, finance and Forex icons, and motion from a Vietnamese or English timed transcript. Use for Auto-Map, component choice, or reviewing mismatched visuals in an episode.
---

Start with the recording and its timed transcript. In Library open Component Talking Head and use Auto-Map. To inspect the identical selection before rendering, run `node src/templates/handpick-plan.mjs transcript.json frames picks.json` from the checkout. With a word-level export carrying a recording SHA-256, pass that SHA as the last argument to verify the source. SRT has cue timing only.

Use the evidence in the clause. A deposit rate and loan rate support a two-bar comparison once both values have been spoken. A mention of foreign exchange supports a two-way exchange diagram. A currency pair with a sourced OHLC series supports candles. For candle data, attach `market: {pair,source,candles}` to the JSON cue mentioning the pair (e.g. EUR/USD). Each candle is [time,open,high,low,close], chronological, in the quoted pair. Check period and provenance before use. Unrecognized phrases can stay on the speaker. Do not invent prices, a direction of movement, or proof of a trade.

Find the reusable rules in `src/templates/talking-head/finance/handpick.ts`. The SVG geometry is from the vendored Tabler library. Use its dedicated payment, currency, risk or cost symbol when appropriate. Topic cards can move on the matching word; quantitative graphics should keep their scale and stay up long enough for comparison. For native QTC renders, retain the more informative scene diagram when one generic icon would remove context.

Check the rendered MP4 at the keyword and again on the next spoken concept. Check the intro question, creator name and spoken subtitle occupy separate rows. Record misses with exact frame/time and source phrase before adding a new rule.

For QTC Navy 1.6, inspect the two dedicated finance components in `src/templates/talking-head/finance/mechanics-v1.cjs`. Keep the two rates on one scale through the spoken difference. For a bank describing its FX service, fix the positions of customer and dealer and show the direction of foreign currency in each transaction. Pack-specific selection and timing live in `app/navy_assets/qtc-navy-ai-v6-1.6.0/`.
