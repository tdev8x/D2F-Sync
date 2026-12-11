import { WebDAVServer } from "@filen/webdav"

const hostname = process.env.HOST || "0.0.0.0"
const port = parseInt(process.env.PORT || "1900", 10)
const email = process.env.FILEN_EMAIL

let server
if (email) {
  const { FilenSDK } = await import("@filen/sdk")
  const sdk = new FilenSDK({ metadataCache: true, connectToSocket: true })
  await sdk.login({
    email,
    password: process.env.FILEN_PASSWORD || "",
    twoFactorCode: process.env.FILEN_2FA || undefined,
  })
  const user = { username: process.env.WEBDAV_USER || "v2", password: process.env.WEBDAV_PASS || "", sdk }
  if (!user.password) console.warn("WEBDAV_PASS rỗng: đặt mật khẩu WebDAV cục bộ.")
  server = new WebDAVServer({ hostname, port, https: false, user, authMode: "basic" })
  await server.start()
  console.log(`filen-webdav gateway (standalone) listening on http://${hostname}:${port}`)
} else {
  server = new WebDAVServer({ hostname, port, https: false, authMode: "basic" })
  await server.start()
  console.log(`filen-webdav gateway (proxy) listening on http://${hostname}:${port}`)
}

for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, async () => {
    try { await server.stop() } catch {}
    process.exit(0)
  })
}
