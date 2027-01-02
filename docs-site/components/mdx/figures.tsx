import type { ReactNode } from 'react';

// The document's line figures: static SVG in the page's own face and colours (`.rd-fig` in global.css), drawn to
// fit the text column. Blue marks what the user does, or a write. A caption is the element's children, so the
// words live in the chapter. A figure too dense for a phone has a narrow layout of its own.

type At = { x: number; y: number };

function Box({ x, y, w, h = 30, label, sub, you }: At & { w: number; h?: number; label: string; sub?: string; you?: boolean }) {
  return (
    <g className={you ? 'you' : undefined}>
      <rect className="box" x={x} y={y} width={w} height={h} rx={4} />
      <text x={x + w / 2} y={y + h / 2 + (sub ? -3 : 4.5)} textAnchor="middle">{label}</text>
      {sub ? <text className="note" x={x + w / 2} y={y + h / 2 + 12} textAnchor="middle">{sub}</text> : null}
    </g>
  );
}

function Note({ x, y, children, anchor = 'middle' }: At & { children: string; anchor?: 'start' | 'middle' | 'end' }) {
  return <text className="note" x={x} y={y} textAnchor={anchor}>{children}</text>;
}

/** An arrow whose path ends on its last point, heading `to`; `plain` draws the line without the head. */
function Edge({ d, x, y, to, dashed, you }: { d: string; dashed?: boolean; you?: boolean } & At & { to: 'r' | 'l' | 'u' | 'd' }) {
  const turn = { r: 0, d: 90, l: 180, u: 270 }[to];
  return (
    <g className={you ? 'you' : undefined}>
      <path className={dashed ? 'edge dashed' : 'edge'} d={`${d}L${x} ${y}`} />
      <path className="head" d="M0 0L-7 -3.5V3.5z" transform={`translate(${x} ${y}) rotate(${turn})`} />
    </g>
  );
}

function Figure({ label, children, caption }: { label: string; children: ReactNode; caption?: ReactNode }) {
  return (
    <figure className="rd-fig not-prose" data-figure={label}>
      {children}
      {caption ? <figcaption>{caption}</figcaption> : null}
    </figure>
  );
}

function Drawing({ w, h, label, on, children }: { w: number; h: number; label: string; on?: 'wide' | 'narrow'; children: ReactNode }) {
  return <svg className={on} viewBox={`0 0 ${w} ${h}`} style={{ maxWidth: w }} role="img" aria-label={label}>{children}</svg>;
}

/** One research round, as the loop it is. */
export function ResearchLoop({ children }: { children?: ReactNode }) {
  const label = '一轮研究：提假设、发布候选、预检与审查、登记、回放、审计与资格、报告与比较、反馈与排序，再回到提假设；登记时满 5 次未复盘要先复盘';
  return (
    <Figure label="research-loop" caption={children}>
      <Drawing w={800} h={246} label={label} on="wide">
        <Box x={0} y={44} w={112} label="你选路线" you />
        <Edge d="M112 59" x={184} y={59} to="r" you />
        <Box x={0} y={176} w={112} h={42} label="你随时可关线" sub="先历史回测，再关" you />
        {['提假设', '发布候选', '预检与审查', '登记'].map((name, i) => <Box key={name} x={186 + i * 148} y={44} w={104} label={name} />)}
        {['反馈与排序', '报告与比较', '审计与资格', '回放'].map((name, i) => <Box key={name} x={186 + i * 148} y={182} w={104} label={name} />)}
        {[290, 438, 586].map((x) => <Edge key={x} d={`M${x} 59`} x={x + 42} y={59} to="r" />)}
        {[334, 482, 630].map((x) => <Edge key={x} d={`M${x} 197`} x={x - 42} y={197} to="l" />)}
        <Edge d="M734 59H758Q774 59 774 75V181Q774 197 758 197" x={736} y={197} to="l" />
        <Edge d="M238 182" x={238} y={76} to="u" />
        <Edge d="M534 44V30Q534 20 524 20H396Q386 20 386 30" x={386} y={42} to="d" />
        <Note x={460} y={14}>没过，改源码重新发布</Note>
        <Box x={630} y={114} w={104} label="复盘并推荐" />
        <Edge d="M660 74" x={660} y={112} to="d" dashed />
        <Edge d="M704 114" x={704} y={76} to="u" dashed />
        <Note x={650} y={98} anchor="end">满 5 次未复盘</Note>
        <Note x={410} y={134}>写完反馈接着做下一个假设，不等你批准</Note>
      </Drawing>
      <Drawing w={340} h={350} label={label} on="narrow">
        <Box x={20} y={0} w={104} label="你选路线" you />
        <Edge d="M72 30" x={72} y={54} to="d" you />
        {['提假设', '发布候选', '预检与审查', '登记'].map((name, i) => <Box key={name} x={20} y={56 + i * 66} w={104} label={name} />)}
        {['反馈与排序', '报告与比较', '审计与资格', '回放'].map((name, i) => <Box key={name} x={216} y={56 + i * 66} w={104} label={name} />)}
        {[86, 152, 218].map((y) => <Edge key={y} d={`M72 ${y}`} x={72} y={y + 34} to="d" />)}
        {[122, 188, 254].map((y) => <Edge key={y} d={`M268 ${y}`} x={268} y={y - 34} to="u" />)}
        <Edge d="M124 269" x={214} y={269} to="r" />
        <Edge d="M216 71" x={126} y={71} to="l" />
        <Edge d="M124 203H138Q146 203 146 195V145Q146 137 138 137" x={126} y={137} to="l" />
        <Note x={152} y={166} anchor="start">没过，</Note>
        <Note x={152} y={181} anchor="start">重发布</Note>
        <Box x={20} y={318} w={104} label="复盘并推荐" />
        <Edge d="M50 284" x={50} y={316} to="d" dashed />
        <Edge d="M94 318" x={94} y={286} to="u" dashed />
        <Note x={104} y={306} anchor="start">满 5 次未复盘</Note>
        <Box x={216} y={312} w={104} h={38} label="你随时可关线" sub="先历史回测" you />
      </Drawing>
    </Figure>
  );
}

/** What a candidate passes before it can be registered, and where a failure leads. */
export function PrecheckLoop({ children }: { children?: ReactNode }) {
  const label = '发布候选后跑最短预检，再由独立 Agent 审查，四项通过才能登记；有故障或未通过就修源码，作为新候选重新发布；只有活动项没过时有例外，见图注';
  return (
    <Figure label="precheck-loop" caption={children}>
      <Drawing w={640} h={126} label={label} on="wide">
        {['发布候选', '最短预检', '独立审查', '可以登记'].map((name, i) => <Box key={name} x={i * 180} y={10} w={100} label={name} />)}
        <Edge d="M100 25" x={178} y={25} to="r" />
        <Edge d="M280 25" x={358} y={25} to="r" />
        <Edge d="M460 25" x={538} y={25} to="r" />
        <Note x={319} y={18}>无故障</Note>
        <Note x={499} y={18}>四项通过</Note>
        <Box x={180} y={90} w={100} label="修源码" />
        <Edge d="M230 40" x={230} y={88} to="d" />
        <Edge d="M410 40V97Q410 105 402 105" x={282} y={105} to="l" />
        <Edge d="M180 105H58Q50 105 50 97" x={50} y={42} to="u" />
        <Note x={238} y={68} anchor="start">有故障</Note>
        <Note x={418} y={68} anchor="start">未通过</Note>
        <Note x={58} y={68} anchor="start">新候选</Note>
      </Drawing>
      <Drawing w={340} h={246} label={label} on="narrow">
        {['发布候选', '最短预检', '独立审查', '可以登记'].map((name, i) => <Box key={name} x={10} y={4 + i * 70} w={100} label={name} />)}
        {[34, 104, 174].map((y) => <Edge key={y} d={`M60 ${y}`} x={60} y={y + 38} to="d" />)}
        <Note x={68} y={128} anchor="start">无故障</Note>
        <Note x={68} y={198} anchor="start">四项通过</Note>
        <Box x={220} y={74} w={100} label="修源码" />
        <Edge d="M110 89" x={218} y={89} to="r" />
        <Edge d="M110 159H262Q270 159 270 151" x={270} y={106} to="u" />
        <Edge d="M270 74V27Q270 19 262 19" x={112} y={19} to="l" />
        <Note x={164} y={82}>有故障</Note>
        <Note x={186} y={152}>未通过</Note>
        <Note x={190} y={12}>新候选</Note>
      </Drawing>
    </Figure>
  );
}

// One service a row, one store a column: w writes, r reads, d reaches through its own Docker proxy, h hosts, o goes out.
const STORES = [['研究账本', '研究'], ['paper 库', 'paper'], ['市场目录', '市场'], ['Docker', 'Docker'], ['外网', '外网']];
const SERVICES: [name: string, caller: string, access: string, outside: string][] = [
  ['ide', '你的浏览器', 'r.r.o', '行情与新闻、远程机器'],
  ['mcp', '你的 Agent', 'w.rd.', ''],
  ['paper', '经 ide', 'rwrdo', '远程机器'],
  ['live', '经 ide', 'rrrd.', ''],
  ['market-import', '定时运行', '..w.o', 'Binance'],
  ['ledger', '读写库的服务', 'hh..o', 'DoltHub（可选）'],
];

function Mark({ x, y, kind }: At & { kind: string }) {
  if (kind === 'w') return <circle className="mark write" cx={x} cy={y} r={6.5} />;
  if (kind === 'r') return <circle className="mark" cx={x} cy={y} r={5.5} />;
  if (kind === 'd') return <rect className="mark" x={x - 5.5} y={y - 5.5} width={11} height={11} rx={1.5} />;
  if (kind === 'h') return <rect className="mark host" x={x - 7.5} y={y - 4.5} width={15} height={9} rx={2} />;
  return <path className="mark" d={`M${x - 5} ${y - 5.5}L${x + 6} ${y}L${x - 5} ${y + 5.5}z`} />;
}

function ServiceGrid({ left, step, first, top, row, boxed }: { left: number; step: number; first: number; top: number; row: number; boxed: boolean }) {
  const bus = (i: number) => first + i * step;
  const line = (i: number) => top + 24 + i * row;
  return (
    <>
      {STORES.map(([name, short], i) => (
        <g key={name}>
          <text x={bus(i)} y={top - 8} textAnchor="middle">{boxed ? name : short}</text>
          <path className="bus" d={`M${bus(i)} ${top + 4}V${line(SERVICES.length - 1) + 16}`} />
        </g>
      ))}
      {SERVICES.map(([name, caller, access, outside], i) => {
        const touched = [...access].flatMap((kind, k) => (kind === '.' ? [] : [k]));
        const end = bus(touched[touched.length - 1]);
        return (
          <g key={name}>
            {/* the row's line breaks at a store the service does not touch */}
            <path className="edge" d={`M${left} ${line(i)}` + [...access].map((kind, k) => (kind === '.' && bus(k) < end ? `H${bus(k) - 8}M${bus(k) + 8} ${line(i)}` : '')).join('') + `H${end}`} />
            {boxed ? <Box x={left - 116} y={line(i) - 14} w={116} h={28} label={name} /> : <text x={0} y={line(i) + 4.5}>{name}</text>}
            {boxed ? <Note x={0} y={line(i) + 4} anchor="start">{caller}</Note> : null}
            {boxed && outside ? <Note x={bus(4) + 14} y={line(i) + 4} anchor="start">{outside}</Note> : null}
            {touched.map((k) => <Mark key={k} x={bus(k)} y={line(i)} kind={access[k]} />)}
          </g>
        );
      })}
    </>
  );
}

function ServiceLegend({ at, gap, y }: { at: number; gap: number[]; y: number }) {
  return (
    <>
      {[['w', '写'], ['r', '只读'], ['d', '经自己的代理'], ['h', '承载'], ['o', '出网']].map(([kind, text], i) => (
        <g key={kind}><Mark x={at + gap[i]} y={y} kind={kind} /><Note x={at + gap[i] + 12} y={y + 4} anchor="start">{text}</Note></g>
      ))}
    </>
  );
}

/** Which service reads or writes which store: services are rows, stores are columns. */
export function ServiceAccess({ children }: { children?: ReactNode }) {
  const label = '服务与存储：mcp 写研究账本，paper 写 paper 库，market-import 写市场目录，其余访问都是只读；mcp、paper、live 各经自己的代理使用 Docker';
  return (
    <Figure label="service-access" caption={children}>
      <Drawing w={800} h={290} label={label} on="wide">
        <ServiceGrid left={206} step={86} first={278} top={22} row={38} boxed />
        <ServiceLegend at={278} gap={[0, 46, 104, 208, 264]} y={278} />
      </Drawing>
      <Drawing w={340} h={262} label={label} on="narrow">
        <ServiceGrid left={98} step={49} first={124} top={22} row={32} boxed={false} />
        <ServiceLegend at={8} gap={[0, 42, 98, 200, 254]} y={250} />
      </Drawing>
    </Figure>
  );
}

/** The ledger's tables; an arrow runs from a table to the one it refers to. */
export function LedgerTables({ children }: { children?: ReactNode }) {
  const wide = 184;
  return (
    <Figure label="ledger-tables" caption={children}>
      <div className="scroll">
        <Drawing w={800} h={364} label="研究账本各表的引用：run 指向 trial，trial 指向登记的网格点，网格点指向登记、候选和源码审查，登记与判断指向研究路线">
          <Box x={0} y={10} w={150} label="line_close" />
          <Box x={186} y={10} w={wide} label="research_line" />
          <Box x={430} y={10} w={150} label="judgment" />
          <Box x={626} y={10} w={174} h={42} label="judgment_subject" sub="另指候选、试验或登记" />
          <Box x={0} y={92} w={150} label="candidate" />
          <Box x={186} y={92} w={wide} label="research_registration" />
          <Box x={0} y={174} w={150} label="source_review" />
          <Box x={186} y={174} w={wide} label="registration_grid_point" />
          <Box x={450} y={174} w={130} label="trial" />
          <Box x={670} y={174} w={130} label="run" />
          <Box x={420} y={258} w={130} label="trial_instrument" />
          <Box x={420} y={294} w={130} label="trial_capture" />
          <Box x={420} y={330} w={130} label="evidence_bundle" />
          <Box x={236} y={294} w={134} label="trial_file" />
          <Box x={236} y={330} w={134} label="evidence" />
          <Box x={36} y={330} w={150} label="evidence_content" />
          <Box x={690} y={258} w={110} label="run_return" />
          <Box x={690} y={294} w={110} label="run_cycle" />
          <Edge d="M150 20" x={184} y={20} to="r" />
          <Edge d="M186 32H168V100" x={152} y={100} to="l" />
          <Edge d="M430 25" x={372} y={25} to="l" />
          <Edge d="M626 25" x={582} y={25} to="l" />
          <Edge d="M278 92" x={278} y={42} to="u" />
          <Edge d="M278 174" x={278} y={124} to="u" />
          <Edge d="M186 183H168V114" x={152} y={114} to="l" />
          <Edge d="M186 196" x={152} y={196} to="l" />
          <Edge d="M450 189" x={372} y={189} to="l" />
          <Note x={411} y={182}>研究试验</Note>
          <Edge d="M370 107H515" x={515} y={172} to="d" />
          <Note x={442} y={101}>对照</Note>
          <Edge d="M670 189" x={582} y={189} to="l" />
          <Edge d="M75 204V230H470" x={470} y={206} to="u" />
          <Note x={278} y={244}>审查读的是预检试验</Note>
          <path className="edge" d="M550 273H566M550 309H566" />
          <Edge d="M550 345H566" x={566} y={206} to="u" />
          <path className="edge" d="M690 273H680" />
          <Edge d="M690 309H680" x={680} y={206} to="u" />
          <Edge d="M370 309" x={418} y={309} to="r" />
          <Edge d="M370 345" x={418} y={345} to="r" />
          <Edge d="M236 345" x={188} y={345} to="l" />
        </Drawing>
      </div>
    </Figure>
  );
}

/** Two gates in a row, each a set of conditions judged together: all hold, or any fails. */
export function EvidenceGates({ children }: { children?: ReactNode }) {
  const gates = [
    {
      title: '第一关：这次回放有效吗', when: '封存时判，几条原因一起列出',
      checks: ['回放完整结束', '审计通过，没有发现', '没有异常记录', '源码、环境、配置与试验一致，覆盖记录与摘要一致', '运行器自检通过', '输入未变，报告和指纹可读'],
      pass: ['有效', '存指标、日收益和持仓周期'], fail: ['无效', '只存原因，指标留空'],
    },
    {
      title: '第二关：能算经济证据吗', when: '每次读取时由代码算出',
      checks: ['有真实成交', '成交、订单、持仓、权益对得上', '原始执行记录在', '源码审查没有失败'],
      pass: ['算经济证据', '可以进入比较前的核对'], fail: ['仅诊断', '指标留空，不算亏损'],
    },
  ];
  return (
    <Figure label="evidence-gates" caption={children}>
      <div className="gates">
        {gates.map((gate) => (
          <section key={gate.title}>
            <header><b>{gate.title}</b><span>{gate.when}</span></header>
            <ul>{gate.checks.map((check) => <li key={check}>{check}</li>)}</ul>
            <dl>
              <div><dt>全过：{gate.pass[0]}</dt><dd>{gate.pass[1]}</dd></div>
              <div><dt>任一不过：{gate.fail[0]}</dt><dd>{gate.fail[1]}</dd></div>
            </dl>
          </section>
        ))}
      </div>
    </Figure>
  );
}
