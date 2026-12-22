import { size, unsafe } from "./router.mjs"

export async function consult(ctx, p, level, prompt, signal) {
  const { id, variant } = p[level]
  const location = { directory: ctx.location.directory }
  const auth = (await ctx.integration.list({ location })).data.find(
    (i) => i.id === "openai",
  )?.connections

  if (
    auth?.length !== 1 ||
    auth[0].method !== "oauth" ||
    auth[0].type !== "credential" ||
    auth[0].status ||
    process.env.OPENAI_API_KEY ||
    process.env.OPENAI_BASE_URL
  )
    throw Error("oauth")

  const m = (await ctx.model.list({ location })).data.find(
    (m) => m.id === id && m.providerID === "openai",
  )

  if (
    !m ||
    m.modelID !== id ||
    !m.variants.some((v) => v.id === variant) ||
    !["low", "medium", "high"].includes(variant)
  )
    throw Error("model")

  signal?.throwIfAborted()
  const model = { providerID: "openai", id, variant }
  const r = await ctx.experimental.generate.text(
    { model, prompt },
    {
      signal: signal
        ? AbortSignal.any([signal, AbortSignal.timeout(150000)])
        : AbortSignal.timeout(150000),
    },
  )
  const text = r.text
    .trim()
    .replace(/^\x60{3}(json)?\s*|\x60{3}$/gi, "")
    .trim()

  if (!text || size(text) > p.replyBytes || unsafe(text)) throw Error("response")

  let data

  try {
    data = JSON.parse(text)
  } catch {
    throw Error("response")
  }

  if (!["ok", "unresolved", "context"].includes(data?.status) || !data.advice)
    throw Error("response")

  return { text, status: data.status }
}
