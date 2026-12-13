const fixture = require("../../data/demo_prs.json");
const { analyze } = require("./lib/analysis");
const { json } = require("./lib/http");

exports.handler = async () => json(200, analyze(fixture.pull_requests, {
  repo: fixture.repo, source: "demo", now: new Date(fixture.reference_time),
}));
