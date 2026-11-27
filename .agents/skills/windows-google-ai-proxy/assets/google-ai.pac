function FindProxyForURL(url, host) {
  host = host.toLowerCase();
  if (host === "gemini.google.com" ||
      host === "geminiweb-pa.clients6.google.com" ||
      host === "one.google.com" ||
      host === "antigravity.google" || dnsDomainIs(host, ".antigravity.google") ||
      host === "gemini.google" || dnsDomainIs(host, ".gemini.google")) {
    return "PROXY sys-proxy-rd-relay.byted.org:8118";
  }
  return "DIRECT";
}