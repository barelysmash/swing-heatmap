import unittest

from shared_market import (
    fetch_market,
    build_historical,
    SCALES,
    finite,
    valid_cap,
)


class SharedMarketTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.payload = fetch_market()
        cls.rows = cls.payload["symbols"]
        cls.fig = build_historical(cls.payload)

    def test_schema(self):
        self.assertEqual(
            self.payload["schema_version"], 2
        )
        self.assertEqual(
            len(self.rows), self.payload["count"]
        )

    def test_period_parity(self):
        for index, period in enumerate(SCALES):
            with self.subTest(period=period):
                trace = self.fig.data[index]

                leaves = {
                    identifier.rsplit("/", 1)[-1]: (
                        value, label, color
                    )
                    for identifier, value, label, color in zip(
                        trace.ids,
                        trace.values,
                        trace.labels,
                        trace.marker.colors,
                    )
                    if value > 0
                }

                expected = {
                    row["ticker"]: row
                    for row in self.rows
                    if valid_cap(row["cap"])
                }

                self.assertEqual(
                    set(leaves), set(expected)
                )

                for ticker, row in expected.items():
                    cap, label, color = leaves[ticker]

                    self.assertEqual(cap, row["cap"])

                    pct = row["returns"][period]

                    if finite(pct):
                        self.assertIn(f"{pct:+.2f}%", label)
                        self.assertEqual(float(color), pct)
                    else:
                        self.assertIn("N/A", label)
                        self.assertEqual(color, "#666666")

                self.assertEqual(
                    trace.marker.cmin, -SCALES[period]
                )
                self.assertEqual(
                    trace.marker.cmax, SCALES[period]
                )

    def test_valuation_quarantine(self):
        for row in self.rows:
            if valid_cap(row["cap"]):
                continue

            for trace in self.fig.data:
                self.assertFalse(
                    any(
                        identifier.endswith("/" + row["ticker"])
                        for identifier in trace.ids
                    )
                )

    def test_coverage(self):
        for period in SCALES:
            actual = sum(
                finite(row["returns"][period])
                for row in self.rows
            )
            self.assertEqual(
                actual, self.payload["coverage"][period]
            )

    def test_period_controls(self):
        self.assertEqual(len(self.fig.data), 5)

        self.assertEqual(
            len(self.fig.layout.updatemenus[0].buttons),
            5,
        )

        self.assertEqual(
            sum(bool(t.visible) for t in self.fig.data),
            1,
        )


if __name__ == "__main__":
    unittest.main()
