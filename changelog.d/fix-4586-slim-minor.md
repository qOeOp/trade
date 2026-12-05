- Live's held-run verdict refuses an order row that names no hedge side (`LIVE_ACCOUNT_RESPONSE`), as its position
  reading already did; it no longer judges one-way rows, which a Live account (hedge mode only) never returns.
- A `product-doctor` run started by a test runner under another doctor run now notes what its own command reached;
  it inherited the outer runner's mark and noted nothing, so the doctor's own tests failed under `doctor.py run`.
