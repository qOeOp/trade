// What the overview's HTTP interface answers (app.ts), the one definition the backend builds and the page
// (ide/web's model/market.ts and its readers) reads, so tsc holds both to the same wire shape. Types only:
// it imports nothing, and the page's build erases it.

/** Long and short positions liquidated, in USD. */
export type Sides = { long: number; short: number };
/** When a kind of data last arrived (ISO), and its last failure while the old value stays. */
export type Status = { updated: string | null; error: string | null };
/** Hourly closes of the last seven days: [open time in seconds, close]. */
export type Line = [number, number][];

export type Coin = {
  symbol: string; base: string; name: string; sector: string; subsector: string | null;
  price: number; change24h: number; volume24h: number; funding: number | null; marketCap: number | null; fdv: number | null;
  change1h: number | null; change4h: number | null; change7d: number | null;
  /** Binance's open interest in USD, its change over 24 hours in percent, and accounts long over short. */
  oi: number | null; oiChange24h: number | null; longShort: number | null;
  /** Liquidations of the last 24 hours in USD, the exchanges' together, or since `Snapshot.liquidationsSince` when later. */
  liquidations: Sides;
};
/** One exchange's market in a coin: open interest in USD, the funding rate and its period in hours. */
export type Market = { oi: number | null; funding: number | null; intervalHours: number | null };
/** `liquidations`: the last 24 hours' on an exchange the overview records, else null. */
export type VenueRow = Market & { venue: string; liquidations: Sides | null };
/** A contract's seven-day line and its coin on each exchange listing it, Binance first. */
export type CoinDetail = { symbol: string; line: Line; venues: VenueRow[] };

export type Options = {
  /** Open interest in USD at the index price, calls and puts. */
  oi: number;
  /** Puts' open interest over calls'. */
  putCall: number | null;
  /** The nearest Friday expiry (`YYYY-MM-DD`, 08:00 UTC) and the strike that pays its holders least. */
  maxPain: { expiry: string; strike: number } | null;
};
/** The whole market beyond the perpetuals (global.ts); changes and premiums in percent. */
export type Global = {
  marketCap: number | null; marketCapChange24h: number | null; btcShare: number | null;
  fearGreed: { value: number; label: string } | null;
  /** USD stablecoins in circulation, and the change over a week of those reported a week ago. */
  stablecoins: { supply: number; change7d: number | null } | null;
  coinbasePremium: number | null; koreaPremium: number | null;
  options: Options | null;
  /** Deribit's implied volatility index of Bitcoin (DVOL), its last hourly close. */
  dvol: number | null;
  /** Of `coins` among the largest with 90 days of history, the share in percent that rose more than Bitcoin. */
  altseason: { index: number; coins: number } | null;
};
/** `liquidationsSince`: when the overview began recording the liquidations Binance, Bybit and OKX push,
 *  all three; null until all three have connected (Gate's come from its hourly stats and cover the whole
 *  day). `sources`: each kind of data's status, by kind. */
export type Snapshot = { sectors: string[]; coins: Coin[]; liquidationsSince: string | null; global: Global; sources: Record<string, Status> };
/** A headline: who published it, whether news or an exchange's announcement, its title and link, when
 *  (milliseconds), and the contracts of the coins it names. */
export type NewsItem = { source: string; kind: "news" | "announcement"; title: string; link: string; at: number; symbols: string[] };
