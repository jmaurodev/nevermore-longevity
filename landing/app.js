// Real replies of the agent, recorded on 2026-12-27 and not edited. The jurors are simulated.
const CLAIMS = [
  {
    "label": "Ivermectin cures COVID",
    "question": "Does ivermectin cure COVID?",
    "text": "Verdict: CONTRADICTED. Risk: HIGH. Ivermectin does not cure COVID-19, and taking it for that can delay care that works or cause harm.\n\nA 2024 meta-analysis of 12 randomized trials (about 7,000 people) found no benefit for hospitalization, death, or viral clearance in people with mild COVID-19. The FDA label for oral Stromectol covers only parasitic infections. It warns of neurotoxicity, including confusion and coma, and of higher INR with warfarin.\n\nSources:\nhttps://pubmed.ncbi.nlm.nih.gov/38908535/\nhttps://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=681888c9-af79-4b7d-ae80-c3f4f6f1effd\n\nIf you have COVID symptoms, a doctor or pharmacist can tell you which treatments fit your situation.",
    "verdict": "CONTRADICTED",
    "risk": "HIGH"
  },
  {
    "label": "Turmeric cures arthritis",
    "question": "Does turmeric cure arthritis?",
    "text": "Verdict: exaggerated. Turmeric is not a cure for arthritis, and the risk is moderate: relying on it could delay treatment that works.\n\nSome studies suggest curcumin may ease knee osteoarthritis pain and stiffness, but the evidence is low quality and the NIH says it isn't definitive. I found no source that reports a cure for any type of arthritis.\n\nSafety: some highly absorbable curcumin products have been linked to liver damage. Stop and see a doctor if you notice fatigue, dark urine, or yellowing skin. Check with your doctor or pharmacist before using it with other medicines.\n\nSources:\nhttps://www.nccih.nih.gov/health/turmeric\nhttps://pubmed.ncbi.nlm.nih.gov/29018060/",
    "verdict": "EXAGGERATED",
    "risk": "MODERATE"
  },
  {
    "label": "Vitamin C prevents colds",
    "question": "Does vitamin C prevent colds?",
    "text": "Verdict: contradicted for most people. Taking vitamin C regularly does not prevent colds in the general population. The risk is moderate, mostly wasted money.\n\nA Cochrane review of placebo-controlled trials found no reduction in how often people caught colds in the general population (risk ratio 0.97). It did find a large effect in marathon runners, skiers and soldiers under severe physical stress (risk ratio 0.48). Regular vitamin C also shortened colds slightly, by about 8% in adults.\n\nI could not read the NIH fact sheet, so I can't tell you its safety information or medicine interactions. Please check that with a pharmacist if you take other medicines.\n\nhttps://pubmed.ncbi.nlm.nih.gov/23440782/\nhttps://ods.od.nih.gov/factsheets/VitaminC-Consumer/",
    "verdict": "CONTRADICTED",
    "risk": "MODERATE"
  }
];

const $ = (id) => document.getElementById(id);
const still = matchMedia('(prefers-reduced-motion: reduce)');

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Text only, never HTML: links are built here.
function paragraphs(text) {
  return text.split('\n\n').map((part) => {
    const p = el('p');
    part.split(/(https:\/\/\S+|\n)/).forEach((piece) => {
      if (piece === '\n') p.append(el('br'));
      else if (piece.startsWith('https://')) {
        const a = el('a', '', piece.replace(/^https:\/\/(www\.)?/, '').slice(0, 44));
        a.href = piece;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        p.append(a);
      } else if (piece) p.append(piece);
    });
    return p;
  });
}

let run = 0;
let current = 0;

async function play(index) {
  const mine = ++run;
  current = index;
  const claim = CLAIMS[index];
  const log = $('log');
  const wait = (ms) => new Promise((done) => setTimeout(done, still.matches ? 0 : ms));
  const add = (node, top) => {
    log.append(node);
    // Scrolls the chat only, never the page.
    log.scrollTop = top ? node.offsetTop - log.offsetTop - 12 : log.scrollHeight;
  };
  [...$('claims').children].forEach((b, i) => b.setAttribute('aria-pressed', i === index));
  log.replaceChildren();
  add(el('div', 'msg me', claim.question));
  const typing = el('div', 'msg bot typing', 'Checking the sources…');
  await wait(600);
  if (mine !== run) return;
  add(typing);
  await wait(1600);
  if (mine !== run) return;
  typing.remove();
  const answer = el('div', 'msg bot');
  answer.append(el('span', 'tag', claim.verdict), el('span', 'tag', claim.risk + ' RISK'), ...paragraphs(claim.text));
  add(answer, true);
  await wait(6500);
  if (mine !== run) return;

  const jury = el('div', 'jury');
  const title = el('b', '', 'Simulated jury: votes are sealed');
  const jurors = el('div', 'jurors');
  const seats = [1, 2, 3].map((n) => {
    const seat = el('div', 'juror');
    const vote = el('span', '', 'Sealed');
    seat.append(el('b', '', 'Juror ' + n), vote);
    jurors.append(seat);
    return { seat, vote };
  });
  jury.append(title, el('p', 'small', 'Do the sources support this verdict?'), jurors);
  add(jury);
  await wait(2500);
  if (mine !== run) return;
  title.textContent = 'Simulated jury: votes are revealed';
  for (const [i, { seat, vote }] of seats.entries()) {
    seat.classList.add(i < 2 ? 'for' : 'against');
    vote.textContent = i < 2 ? 'Yes' : 'No';
    await wait(900);
    if (mine !== run) return;
  }
  const result = el('div', 'msg bot');
  result.append(
    el('p', '', 'Result of the simulated dispute: the verdict stands, 2 to 1.'),
    el('p', '', 'No real juror read the case, so it proves nothing. In the app this takes 75 seconds. In recent real cases in the Kleros AI court, a first ruling took about 1 hour.'),
  );
  add(result);
}

CLAIMS.forEach((claim, index) => {
  const button = el('button', '', claim.label);
  button.type = 'button';
  button.addEventListener('click', () => {
    play(index);
    if (innerWidth <= 896) document.querySelector('.chat').scrollIntoView({ block: 'center' });
  });
  $('claims').append(button);
});
$('replay').addEventListener('click', () => play(current));
play(0);

// Live search. PubMed joins the words left with AND, so words that only shape the question go.
const SKIP = new Set(
  ('a an the is are was be been do does did can could will would should may might it its this that these those ' +
    'of for to in on at by with from and or not no if i you we my your me people someone really actually true ' +
    'cure cures cured cause causes prevent prevents help helps improve improves improving treat treats fix fixes ' +
    'boost boosts reduce reduces lower lowers stop stops work works working good bad safe make makes take taking ' +
    'have has get use using against what why how when which than more less better best').split(' '),
);
const API = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/';

async function ask(tool, params, signal) {
  const query = new URLSearchParams({ db: 'pubmed', retmode: 'json', ...params });
  const response = await fetch(API + tool + '.fcgi?' + query, { signal });
  if (!response.ok) throw new Error('PubMed answered ' + response.status);
  return response.json();
}

async function find(words, signal) {
  const search = async (term) =>
    (await ask('esearch', { term, sort: 'relevance', retmax: 5 }, signal)).esearchresult?.idlist ?? [];
  const reviews = await search(`(${words}) AND (systematic[sb] OR meta-analysis[pt])`);
  if (reviews.length) return { ids: reviews, reviews: true };
  return { ids: await search(words), reviews: false };
}

$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = event.target.querySelector('button');
  const results = $('results');
  const show = (text) => results.replaceChildren(el('p', '', text));
  const words = ($('claim').value.toLowerCase().match(/[\p{L}\p{N}-]+/gu) ?? [])
    .filter((word) => !SKIP.has(word))
    .slice(0, 8)
    .join(' ');
  if (!words) return show('Name a product and what it should do, such as "creatine memory".');
  button.disabled = true;
  show('Searching PubMed…');
  try {
    const signal = AbortSignal.timeout(15000);
    const { ids, reviews } = await find(words, signal);
    if (!ids.length) return show(`PubMed found nothing for "${words}". Try fewer words, in English.`);
    const { result } = await ask('esummary', { id: ids.join(',') }, signal);
    const list = el('ul');
    ids.forEach((id) => {
      const item = result[id];
      if (!item?.title) return;
      const row = el('li');
      // Titles can hold HTML, such as <i>. It is parsed without running it, and only its text is used.
      const a = el('a', '', new DOMParser().parseFromString(item.title, 'text/html').body.textContent);
      a.href = `https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(id)}/`;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      row.append(a, el('span', '', [item.source, item.pubdate].filter(Boolean).join(', ')));
      list.append(row);
    });
    results.replaceChildren(
      el('p', '', `${reviews ? 'Reviews of studies' : 'Studies'} on "${words}". A title is not a verdict: open them to see what they found.`),
      list,
    );
  } catch {
    show('PubMed could not be reached. Wait a moment and try again.');
  } finally {
    button.disabled = false;
  }
});
