const { json } = require("./lib/http");
exports.handler = async () => json(200, { status: "ok" });
