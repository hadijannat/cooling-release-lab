import http from "node:http";
import { pathToFileURL } from "node:url";
const { default: worker } = await import(pathToFileURL(process.argv[2]));
const server = http.createServer(async (req, res) => {
  const r = await worker.fetch(
    new Request("http://127.0.0.1" + req.url, { method: req.method }),
  );
  res.writeHead(r.status, Object.fromEntries(r.headers));
  res.end(Buffer.from(await r.arrayBuffer()));
});
server.listen(Number(process.env.PORT ?? 8098), "127.0.0.1", () =>
  console.log("http://127.0.0.1:" + server.address().port),
);
