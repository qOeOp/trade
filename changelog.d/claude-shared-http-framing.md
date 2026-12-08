- Services (fix): the IDE, Paper and first-run services refuse a POST whose body is framed by `Transfer-Encoding` or
  by more than one `Content-Length` (400, and the connection closes) instead of reading a chunked body as empty and
  leaving it on a kept-alive connection; a request with a second `Host` or `Sec-Fetch-Site` header is refused as
  untrusted instead of being judged by its first (#4963).
