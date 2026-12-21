"""What every product package shares: the refusal type (errors) and catalogue (refusals), the strategy's runtime
failure receipts (failures), temporary and checkout locations (paths), the profile directory (profiles), UTC days and
months (clock), atomic file writes (files), the small HTTP services' helpers (http), temporary directories removed when their process ends (leftovers) and the product's version and
its line (version, which takes a line's form from `deploy.generation`); no other module of it imports another product
package."""
