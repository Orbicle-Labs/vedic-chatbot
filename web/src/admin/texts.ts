// The admin screens' texts in English and Hindi, by key. Kept apart from the chat page's
// strings.ts, so each file stays well inside the repo guard's limit of Indic letters.
// The Hindi is a draft for the society to check.

import type { Lang } from '../strings.ts';

const EN: Record<string, string> = {
  'admin.title': 'Review and numbers',
  'admin.token_label': 'Admin token',
  'admin.token_hint': 'Paste the token you were given. It stays in this browser tab only and is sent only to the review API.',
  'admin.open': 'Open',
  'admin.checking': 'Checking',
  'admin.close': 'Close the session',
  'admin.tab.review': 'Review',
  'admin.tab.numbers': 'Numbers',
  'admin.kind.draft': 'Drafts',
  'admin.kind.reported': 'Reported',
  'admin.kind.approved': 'Approved',
  'admin.kind.retired': 'Retired',
  'admin.lists': 'Lists',
  'admin.empty': 'Nothing here.',
  'admin.more': 'Load more',
  'admin.loading': 'Loading',
  'admin.reports_count': '{count} reports',
  'admin.reports_count.one': '{count} report',
  'admin.no_answer': 'asked before answers were kept',
  'admin.pick': 'Choose an item to read it with its sources.',
  'admin.back': 'Back to the list',
  'admin.status.draft': 'Draft',
  'admin.status.reported': 'Reported',
  'admin.status.approved': 'Approved',
  'admin.status.retired': 'Retired',
  'admin.asked': 'Asked {at}',
  'admin.answer': 'The answer',
  'admin.no_shown_answer': 'There is no written answer to show. Either it was given before answers were kept, or it was a fixed reply, such as "not found", or a list. It cannot be approved.',
  'admin.fixed_reply': 'The visitor saw this reply:',
  'admin.sources': 'Sources',
  'admin.sources_hint': 'Each passage the answer cites, whole as it is stored, under its reference.',
  'admin.reports': 'Reports',
  'admin.report_note_none': 'no note',
  'admin.history': 'History',
  'admin.approve': 'Approve',
  'admin.retire': 'Retire',
  'admin.note': 'Note, if you wish',
  'admin.reason': 'Reason, required',
  'admin.saving': 'Saving',
  'admin.saved.approved': 'Approved. It is now served to visitors.',
  'admin.saved.retired': 'Retired.',
  'admin.unservable_mark': 'not served',
  'admin.unservable_line': 'Not served to visitors: {why}. The service answers this question as if it had no approved answer.',

  'admin.unauthorized': 'The token was not accepted.',
  'admin.not_found': 'This item no longer exists.',
  'admin.wrong_status': 'This action does not fit the item as it is now. Reload it.',
  'admin.bad_request': 'The request was not accepted. Check the note or the reason.',
  'admin.store_down': 'The review store cannot be reached just now. Try again later.',
  'admin.too_many': 'Too many wrong tokens from this address. Wait ten minutes, then try again.',
  'admin.unservable': 'This answer cannot be approved: it could not be served to visitors as it is shown here ({why}).',
  'error.network': 'The connection was lost. Please try again.',
  'error.generic': 'Something went wrong. Please try again.',

  'numbers.window': 'Window',
  'numbers.days': '{days} days',
  'numbers.generated': 'As of {at}',
  'numbers.questions': 'Questions',
  'numbers.cost': 'Cost',
  'numbers.declined': 'Declined',
  'numbers.cost_chart': 'Cost per day, US dollars',
  'numbers.no_cost': 'No cost is recorded for these days yet.',
  'numbers.chart_keys': 'Use the left and right arrow keys to read each day.',
  'numbers.per_day': 'Per day',
  'numbers.date': 'Date',
  'numbers.stages': 'Time per stage, milliseconds',
  'numbers.stage': 'Stage',
  'numbers.p50': 'Median',
  'numbers.p90': '90th percentile',
  'numbers.count': 'Count',
  'numbers.decisions': 'Decisions',
  'numbers.decision': 'Decision',
  'numbers.share': 'Share',
  'numbers.top': 'Most asked questions',
  'numbers.top_note': 'Only questions asked at least {count} times are shown.',
  'numbers.none': 'No question was asked that often.',

  // the pipeline's stages in the time-per-stage table, by name (an unknown stage as it came)
  'stage_name.approved_exact': 'Look up an approved answer, first',
  'stage_name.understand': 'Understand the question',
  'stage_name.approved': 'Look up an approved answer',
  'stage_name.search': 'Search the library',
  'stage_name.select': 'Choose the passages',
  'stage_name.plan': 'Split into parts',
  'stage_name.read': 'Read the commentaries',
  'stage_name.write': 'Write',
  'stage_name.check': 'Check',
  'stage_name.gap': 'Search once more',

  // codes the API sends, shown by name
  'code.answered': 'answered',
  'code.partial': 'partial',
  'code.declined': 'declined',
  'code.approved': 'approved',
  'code.clarify': 'clarify',
  'code.blocked': 'blocked',
  'code.retired': 'retired',
  'code.other': 'other',
  'code.wrong': 'wrong',
  'code.unclear': 'unclear',
  'code.offensive': 'offensive',
  // a decline whose writer was cut off before anything could be shown: a fault, kept out of the
  // declines (a refused writer is an error, never this code)
  'code.writer_cut_off': 'cut off while writing',

  // why an approved answer is not served (audit 2.1), by name; an unknown reason as it came
  'unservable.decision_unknown': 'its decision was not kept',
  'unservable.no_sentence': 'it has no sentence',
  'unservable.parts_mismatch': 'its sentences do not match their parts',
  'unservable.part_unknown': 'a sentence is under a part that was not kept',
  'unservable.sentence_uncited': 'a sentence cites no source',
  'unservable.citation_unnumbered': 'a citation has no reference number',
  'unservable.unreadable': 'the stored answer cannot be read',
  'unservable.unknown': 'the cause is not known',
};

const HI: Record<string, string> = {
  'admin.title': 'समीक्षा और आँकड़े',
  'admin.token_label': 'व्यवस्थापक टोकन',
  'admin.token_hint': 'आपको दिया गया टोकन यहाँ चिपकाएँ। यह केवल इसी टैब में रहता है और केवल समीक्षा सेवा को भेजा जाता है।',
  'admin.open': 'खोलें',
  'admin.checking': 'जाँच हो रही है',
  'admin.close': 'सत्र बंद करें',
  'admin.tab.review': 'समीक्षा',
  'admin.tab.numbers': 'आँकड़े',
  'admin.kind.draft': 'मसौदे',
  'admin.kind.reported': 'शिकायत वाले',
  'admin.kind.approved': 'अनुमोदित',
  'admin.kind.retired': 'हटाए गए',
  'admin.lists': 'सूचियाँ',
  'admin.empty': 'यहाँ कुछ नहीं है।',
  'admin.more': 'और दिखाएँ',
  'admin.loading': 'लोड हो रहा है',
  'admin.reports_count': '{count} शिकायतें',
  'admin.reports_count.one': '{count} शिकायत',
  'admin.no_answer': 'उत्तर सहेजे जाने से पहले पूछा गया',
  'admin.pick': 'किसी उत्तर को उसके स्रोतों सहित पढ़ने के लिए चुनें।',
  'admin.back': 'सूची पर लौटें',
  'admin.status.draft': 'मसौदा',
  'admin.status.reported': 'शिकायत मिली',
  'admin.status.approved': 'अनुमोदित',
  'admin.status.retired': 'हटाया गया',
  'admin.asked': '{at} को पूछा गया',
  'admin.answer': 'उत्तर',
  'admin.no_shown_answer': 'दिखाने के लिए कोई लिखा हुआ उत्तर नहीं है। या तो यह उत्तर सहेजे जाने से पहले दिया गया था, या यह कोई तय उत्तर था, जैसे "नहीं मिला", या एक सूची। इसे अनुमोदित नहीं किया जा सकता।',
  'admin.fixed_reply': 'आगंतुक ने यह उत्तर देखा:',
  'admin.sources': 'स्रोत',
  'admin.sources_hint': 'उत्तर जिन अंशों का हवाला देता है, हर अंश पूरा, जैसा सहेजा गया है, अपने संदर्भ के नीचे।',
  'admin.reports': 'शिकायतें',
  'admin.report_note_none': 'कोई टिप्पणी नहीं',
  'admin.history': 'इतिहास',
  'admin.approve': 'अनुमोदित करें',
  'admin.retire': 'हटाएँ',
  'admin.note': 'टिप्पणी, चाहें तो',
  'admin.reason': 'कारण, आवश्यक',
  'admin.saving': 'सहेजा जा रहा है',
  'admin.saved.approved': 'अनुमोदित हो गया। अब यह आगंतुकों को दिखाया जाएगा।',
  'admin.saved.retired': 'हटा दिया गया।',
  'admin.unservable_mark': 'आगंतुकों को नहीं दिखता',
  'admin.unservable_line': 'आगंतुकों को नहीं दिखाया जाता: {why}। सेवा इस प्रश्न का उत्तर ऐसे देती है मानो इसका कोई अनुमोदित उत्तर न हो।',

  'admin.unauthorized': 'टोकन स्वीकार नहीं हुआ।',
  'admin.not_found': 'यह उत्तर अब मौजूद नहीं है।',
  'admin.wrong_status': 'उत्तर की अभी की स्थिति में यह काम नहीं हो सकता। इसे फिर से खोलें।',
  'admin.bad_request': 'अनुरोध स्वीकार नहीं हुआ। टिप्पणी या कारण देख लें।',
  'admin.store_down': 'समीक्षा का भंडार अभी उपलब्ध नहीं है। थोड़ी देर बाद प्रयास करें।',
  'admin.too_many': 'इस पते से बहुत बार गलत टोकन डाला गया। दस मिनट रुककर फिर प्रयास करें।',
  'admin.unservable': 'इसे अनुमोदित नहीं किया जा सकता: यह आगंतुकों को वैसा नहीं दिखाया जा सकता जैसा यहाँ दिखता है ({why})।',
  'error.network': 'संपर्क टूट गया। कृपया फिर से प्रयास करें।',
  'error.generic': 'कुछ गड़बड़ हो गई। कृपया फिर से प्रयास करें।',

  'numbers.window': 'अवधि',
  'numbers.days': '{days} दिन',
  'numbers.generated': '{at} तक',
  'numbers.questions': 'प्रश्न',
  'numbers.cost': 'खर्च',
  'numbers.declined': 'उत्तर नहीं मिला',
  'numbers.cost_chart': 'प्रतिदिन का खर्च, अमेरिकी डॉलर में',
  'numbers.no_cost': 'इन दिनों का कोई खर्च अभी दर्ज नहीं है।',
  'numbers.chart_keys': 'हर दिन पढ़ने के लिए बाएँ और दाएँ तीर वाली कुंजियाँ दबाएँ।',
  'numbers.per_day': 'प्रतिदिन',
  'numbers.date': 'तारीख',
  'numbers.stages': 'हर चरण का समय, मिलीसेकंड में',
  'numbers.stage': 'चरण',
  'numbers.p50': 'माध्यिका',
  'numbers.p90': '90वाँ प्रतिशतक',
  'numbers.count': 'संख्या',
  'numbers.decisions': 'निर्णय',
  'numbers.decision': 'निर्णय',
  'numbers.share': 'हिस्सा',
  'numbers.top': 'सबसे अधिक पूछे गए प्रश्न',
  'numbers.top_note': 'केवल वे प्रश्न दिखाए गए हैं जो कम से कम {count} बार पूछे गए।',
  'numbers.none': 'कोई प्रश्न इतनी बार नहीं पूछा गया।',

  'stage_name.approved_exact': 'अनुमोदित उत्तर देखना, सबसे पहले',
  'stage_name.understand': 'प्रश्न समझना',
  'stage_name.approved': 'अनुमोदित उत्तर देखना',
  'stage_name.search': 'पुस्तकालय में खोज',
  'stage_name.select': 'अंश चुनना',
  'stage_name.plan': 'भागों में बाँटना',
  'stage_name.read': 'भाष्य पढ़ना',
  'stage_name.write': 'लिखना',
  'stage_name.check': 'जाँच',
  'stage_name.gap': 'एक बार और खोज',

  'code.answered': 'उत्तर दिया',
  'code.partial': 'आंशिक',
  'code.declined': 'उत्तर नहीं मिला',
  'code.approved': 'अनुमोदित',
  'code.clarify': 'स्पष्टीकरण माँगा',
  'code.blocked': 'रोका गया',
  'code.retired': 'हटाया गया',
  'code.other': 'अन्य',
  'code.wrong': 'गलत',
  'code.unclear': 'अस्पष्ट',
  'code.offensive': 'आपत्तिजनक',
  'code.writer_cut_off': 'लिखते समय कट गया',

  'unservable.decision_unknown': 'इसका निर्णय सहेजा नहीं गया',
  'unservable.no_sentence': 'इसमें कोई वाक्य नहीं है',
  'unservable.parts_mismatch': 'इसके वाक्य अपने भागों से मेल नहीं खाते',
  'unservable.part_unknown': 'एक वाक्य ऐसे भाग में है जो सहेजा नहीं गया',
  'unservable.sentence_uncited': 'एक वाक्य किसी स्रोत का हवाला नहीं देता',
  'unservable.citation_unnumbered': 'एक हवाले की कोई संदर्भ संख्या नहीं है',
  'unservable.unreadable': 'सहेजा गया उत्तर पढ़ा नहीं जा सकता',
  'unservable.unknown': 'कारण ज्ञात नहीं है',
};

const TEXTS: Record<Lang, Record<string, string>> = { en: EN, hi: HI };

export function adminKeys(lang: Lang): string[] {
  return Object.keys(TEXTS[lang]);
}

/** As the chat page's `t`: a count of exactly 1 takes the key's `.one` text: "1 report". */
export function at(key: string, values: Record<string, string | number> = {}, lang: Lang = 'en'): string {
  const texts = TEXTS[lang];
  const one = values['count'] === 1 ? texts[`${key}.one`] : undefined;
  const text = one ?? texts[key] ?? texts['error.generic'] ?? key;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name]) : whole));
}

/** A code the API sends (a decision, a status, a report kind), by its name; an unknown code as is. */
/** A pipeline stage in the time-per-stage table, by its name; an unknown stage as it came. Apart
 *  from `code`, because "approved" is both a decision and a stage. */
export function stageName(value: string, lang: Lang = 'en'): string {
  return TEXTS[lang][`stage_name.${value}`] ?? value;
}

export function code(value: string, lang: Lang = 'en'): string {
  return TEXTS[lang][`code.${value}`] ?? value;
}

/** Why an approved answer is not served (audit 2.1), by name. The item's own field may carry the
 *  error's class after a colon (unreadable:KeyError): it is kept, in brackets, as it came. An
 *  unknown reason shows as it came. */
export function unservableName(why: string, lang: Lang = 'en'): string {
  const colon = why.indexOf(':');
  const reason = colon < 0 ? why : why.slice(0, colon);
  const detail = colon < 0 ? '' : why.slice(colon + 1);
  const named = TEXTS[lang][`unservable.${reason}`] ?? reason;
  return detail === '' ? named : `${named} (${detail})`;
}

/** A refusal's text, by its message key. A key with a place for a reason (admin.unservable) names
 *  the reason the API sent, or "not known" when it sent none. */
export function refusalText(key: string, reason: string | undefined, lang: Lang = 'en'): string {
  return at(key, { why: unservableName(reason ?? 'unknown', lang) }, lang);
}

export function usd(value: number): string {
  return `$${value.toFixed(2)}`;
}

export function percent(share: number | null): string {
  return share === null ? '–' : `${Math.round(share * 100)}%`;
}

export function day(iso: string): string {
  return iso.slice(0, 10);
}

export function moment(iso: string): string {
  return iso.replace('T', ' ').slice(0, 16);
}
