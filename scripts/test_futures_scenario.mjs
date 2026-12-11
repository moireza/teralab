import assert from "node:assert/strict";
import test from "node:test";
import calculator from "../dist/assets/tools.js";

const {trade, returnScenario, returnPlot} = calculator;
const example = {side: "long", week: "2026-11-23", bid: 58, ask: 60, request: 1,
  depth: 1, fee: 0.5, final: 63, model: ""};

function close(actual, expected) {
  assert.ok(Math.abs(actual - expected) < 1e-10, `${actual} versus ${expected}`);
}

test("the surface matches cash at the touch, the fill cap and fee-adjusted break-even", () => {
  for (const [overrides, hours, filled, cash] of [
    [{}, 168, 1, 420],
    [{side: "short", week: "2026-03-23", depth: 0.75, final: 55}, 167, 0.75, 313.125],
    [{side: "short", week: "2026-10-19", depth: 0.5, final: 62}, 169, 0.5, -380.25],
    [{bid: -15, ask: -10, final: -14}, 168, 1, -756],
  ]) {
    const position = trade({...example, ...overrides});
    const scenario = returnScenario(position, 10000);
    assert.equal(position.hours, hours);
    assert.equal(scenario.maxFill, filled);
    close(position.net, cash);
    close(scenario.current, cash / 100);
    close(scenario.at(position.final, filled), scenario.current);
    close(scenario.at(position.final, filled / 2), scenario.current / 2);
    close(scenario.at(scenario.breakEven, filled), 0);
    close(scenario.at(scenario.low, 0), 0);
  }
});

test("missing capital or size leaves cash intact and pending settlement adds no current-case marker", () => {
  const position = trade(example);
  for (const capital of [null, "", 0, -1, Infinity]) {
    assert.throws(() => returnScenario(position, capital));
    assert.equal(position.net, 420);
  }
  const noFill = trade({...example, depth: 0});
  assert.equal(noFill.net, 0);
  assert.throws(() => returnScenario(noFill, 10000), /Ingen fyll/);
  const pending = returnScenario(trade({...example, final: ""}), 10000);
  assert.equal(pending.current, null);
  assert.doesNotMatch(returnPlot(pending), /<circle|NaN|Infinity/);
  assert.match(returnPlot(returnScenario(position, 10000)), /<circle/);
});
