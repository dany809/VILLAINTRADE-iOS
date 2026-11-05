# Chart workstation

The Windows chart uses authenticated provider observations. Candles, indicators, drawings and account overlays share the existing Markets workspace; the chart does not submit orders. HFM Forex, Gold and stock/CFD data still require the supported MT5 terminal and official SDK.

## Daily use

1. Open Markets, choose the market, then select the exact provider instrument. Load broker instruments when you need its exact spelling or suffix.
2. Load verified market. Quotes and history appear independently as their requests finish. Pending, missing, cached and last-known observations retain their labels; a missing quote does not prevent available history from rendering.
3. Use the seven common timeframes in the toolbar, or More timeframes for the other fourteen. All 21 periods remain available; the selected uncommon period appears in the More label. Provider support and history depth vary. Forming candles are display-only; strategy inputs continue to use completed candles.
4. Use wheel zoom or drag to pan. Reset view fits the supplied history; Go to latest restores following the newest observations. Focus mode hides the side and bottom panels without deleting studies or drawings; fullscreen is also available.
5. Choose indicators from the studies control. Study values are calculated locally from the supplied candles, not independent market evidence or native MQL5 indicator buffers. Tick volume remains identified as tick volume.
6. Draw levels, trend lines, Fibonacci tools or measurement objects. Use Objects to edit/remove drawings, Undo/Redo to recover edits, and Save layout & drawings to retain the layout for that instrument and timeframe.
7. A risk/reward plan requires your entry, stop and target. It shows a price-distance ratio before costs, not a sized order, execution, expected profit or approval. It does not change account exposure.
8. Enable the explicitly labeled 5-second refresh when you want repeated observations while Markets is visible. Only one refresh is active at a time; hidden pages pause this work. Broker/network delays remain visible and no intervening prices are invented.

The default dark chart background is black. An explicitly selected light theme remains available under Chart properties. Prices use adaptive display precision so very small crypto observations do not become a displayed zero merely through rounding.

## Keyboard and data

Use the Help menu for the complete shortcuts. F10 toggles Focus, F11 toggles fullscreen, Home fits history, End follows latest, +/− zoom, Ctrl+I opens indicators, Ctrl+B opens objects, and Ctrl+Z/Ctrl+Y undo/redo drawings. Shortcuts do not intercept typing inside inputs or dialogs.

File provides PNG and provider-candle CSV exports. CSV retains raw timestamp provenance where supplied. Research30 sampled observations stay a separately labeled line; they are not turned into invented OHLC candles. Foreground price alerts require fresh observations and the open application.

Tools contains the single Open full native MT5 command. Duplicate launch buttons have been removed. Help retains the explanation of terminal requirements.

## Workspace responsiveness

Background refresh retains unchanged controls, table rows, selected text and reading position. New account information, stale-state warnings, council messages and research evidence still update. Council decisions expire on their independent clock even when no new response arrives.

The simulated journal and Research30 theses show 50 records per page. Use Previous, Next or the page selector to reach every record returned by the backend. Research comparison selections carry across pages. The displayed count describes loaded records; pagination does not delete history or change the backend's retrieval limits.

## Troubleshooting and boundaries

Use Check feed for provider details. Keep explicit broker timestamp policies scoped to the intended account; this update does not change their interpretation or relax freshness validation. Reset view recovers a chart panned outside the available prices while retaining valid studies/drawings.

Provider outages, unavailable depth and missing history remain unavailable states. Advanced native MT5 execution, MQL5 programs, native Strategy Tester and broker-specific order management are separate capabilities. Real-money execution remains locked. No comparison claim against another chart product or profitability claim follows from these improvements.
