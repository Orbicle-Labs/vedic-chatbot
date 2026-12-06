// The page's own texts in English and Hindi: one translations file (X1.4). By key: the API's
// message keys (stage.*, error.*, limits.*, mode.off, report.failed) and the page's labels (ui.*).
// Fixed replies chosen by code (fixed_text) never come from here: the page shows them as given,
// and the answer itself comes in the language of the question, whatever the interface language.
// The Hindi is a draft for the society to check.

import type { StageLine } from './stream/answer.ts';

export type Lang = 'en' | 'hi';
export const LANGS: readonly Lang[] = ['en', 'hi'];
export type Values = Record<string, string | number>;

type Texts = Record<string, string>;

const EN: Texts = {
  'ui.title': 'Ask the Vedic library',
  'ui.subtitle': 'Answers come only from the commentaries in the library, each with its reference.',
  'ui.privacy': 'Questions are stored to improve the service, so please do not enter personal details.',
  'ui.language': 'Language',
  'ui.placeholder': 'Ask about a mantra, a commentator or a teaching',
  'ui.ask': 'Ask',
  'ui.asking': 'Answering',
  'ui.you': 'You asked',
  'ui.references': 'References',
  'ui.related': 'Related mantras',
  'ui.mantra': 'The mantra',
  'ui.approved': 'Approved by the review committee',
  'ui.retry': 'Try again',
  'ui.more': 'and {count} more',
  'ui.quote': 'Quoted text',
  'ui.list_total': '{count} mantras in all',
  'ui.list_total.one': '{count} mantra in all',
  'ui.chars_left': '{count} characters left',
  'ui.chars_left.one': '{count} character left',
  'ui.detailed': 'Detailed answer',
  'ui.detailed_tag': 'detailed answer',
  'ui.report': 'Report this answer',
  'ui.report_title': 'What is wrong with this answer?',
  'ui.report_kind.wrong': 'It is wrong',
  'ui.report_kind.unclear': 'It is unclear',
  'ui.report_kind.offensive': 'It is offensive',
  'ui.report_kind.other': 'Something else',
  'ui.report_note': 'More words, if you wish. Please write no personal details.',
  'ui.report_send': 'Send report',
  'ui.report_sending': 'Sending',
  'ui.cancel': 'Cancel',
  'ui.report_thanks': 'Thank you. This answer is marked for review.',
  'ui.sending': 'Sending your question',
  'ui.seconds': '{count} s',
  'ui.summary': 'Summary',
  'ui.summary_note': 'This sums up the checked statements below. Each statement carries its reference.',
  'ui.summary_pending': 'The answer is ready. Its summary is being written.',
  'ui.summary_pending_hint': 'You can read the statements below while you wait.',
  'ui.who_said_what': 'Who said what',
  'ui.statements': '{count} statements',
  'ui.statements.one': '{count} statement',
  'ui.answer_ready': 'The answer is ready.',
  'ui.welcome_title': 'How it works',
  'ui.welcome_1': 'Ask in English or Hindi, in Devanagari or in Roman letters. The answer comes in the language you ask in.',
  'ui.welcome_2': 'Every statement in an answer carries its reference to the commentary it comes from.',
  'ui.welcome_3': 'When the library holds no answer, the page says so instead of guessing.',

  // stage lines: the start text, and the text with the count once the stage is done
  'stage.understand': 'Understanding the question',
  'stage.search': 'Searching the library',
  'stage.search.done': 'Found {count} passages',
  'stage.search.done.one': 'Found {count} passage',
  'stage.select': 'Choosing the passages',
  'stage.select.done': 'Chose {count} passages',
  'stage.select.done.one': 'Chose {count} passage',
  'stage.plan': 'Splitting the question into parts',
  'stage.plan.done': 'Split into {count} parts',
  'stage.plan.done.one': 'Kept as {count} part',
  'stage.read': 'Reading the commentaries',
  'stage.read.done': 'Read {count} commentaries',
  'stage.read.done.one': 'Read {count} commentary',
  'stage.write': 'Writing',
  'stage.check': 'Checking',
  'stage.check.done': 'Checked {count} points',
  'stage.check.done.one': 'Checked {count} point',
  'stage.gap': 'Looking once more',
  'stage.summary': 'Summing up the answer',
  'stage.unknown': 'Working',

  // replies the API sends as a key, not as a fixed text
  'error.generic': 'Something went wrong. Please try again.',
  'error.network': 'The connection was lost. Please try again.',
  'mode.off': 'The service is paused. Please try later.',
  'limits.address_minute': 'Too many questions at once. Please wait a minute and try again.',
  'limits.session_minute': 'Too many questions at once. Please wait a minute and try again.',
  'limits.address_day': 'You have asked many questions today. Please come back tomorrow.',
  'report.failed': 'The report could not be stored just now. Please try again later.',
};

const HI: Texts = {
  'ui.title': 'वैदिक पुस्तकालय से पूछें',
  'ui.subtitle': 'उत्तर केवल पुस्तकालय के भाष्यों से आते हैं, और हर उत्तर के साथ उसका संदर्भ होता है।',
  'ui.privacy': 'सेवा को बेहतर बनाने के लिए प्रश्न सहेजे जाते हैं, इसलिए कृपया कोई निजी जानकारी न लिखें।',
  'ui.language': 'भाषा',
  'ui.placeholder': 'किसी मन्त्र, भाष्यकार या शिक्षा के बारे में पूछें',
  'ui.ask': 'पूछें',
  'ui.asking': 'उत्तर बन रहा है',
  'ui.you': 'आपने पूछा',
  'ui.references': 'संदर्भ',
  'ui.related': 'सम्बन्धित मन्त्र',
  'ui.mantra': 'मन्त्र',
  'ui.approved': 'समीक्षा समिति द्वारा अनुमोदित',
  'ui.retry': 'फिर से प्रयास करें',
  'ui.more': 'और {count} मन्त्र',
  'ui.quote': 'उद्धृत पाठ',
  'ui.list_total': 'कुल {count} मन्त्र',
  'ui.list_total.one': 'कुल {count} मन्त्र',
  'ui.chars_left': '{count} अक्षर बाकी',
  'ui.chars_left.one': '{count} अक्षर बाकी',
  'ui.detailed': 'विस्तृत उत्तर',
  'ui.detailed_tag': 'विस्तृत उत्तर',
  'ui.report': 'इस उत्तर की शिकायत करें',
  'ui.report_title': 'इस उत्तर में क्या ठीक नहीं है?',
  'ui.report_kind.wrong': 'यह गलत है',
  'ui.report_kind.unclear': 'यह स्पष्ट नहीं है',
  'ui.report_kind.offensive': 'यह आपत्तिजनक है',
  'ui.report_kind.other': 'कुछ और',
  'ui.report_note': 'चाहें तो कुछ और लिखें। कृपया कोई निजी जानकारी न लिखें।',
  'ui.report_send': 'शिकायत भेजें',
  'ui.report_sending': 'भेजी जा रही है',
  'ui.cancel': 'रद्द करें',
  'ui.report_thanks': 'धन्यवाद। यह उत्तर समीक्षा के लिए चिह्नित कर दिया गया है।',
  'ui.sending': 'प्रश्न भेजा जा रहा है',
  'ui.seconds': '{count} सेकंड',
  'ui.summary': 'सार',
  'ui.summary_note': 'यह नीचे दिए गए जाँचे हुए कथनों का सार है। हर कथन के साथ उसका संदर्भ है।',
  'ui.summary_pending': 'उत्तर तैयार है। उसका सार लिखा जा रहा है।',
  'ui.summary_pending_hint': 'प्रतीक्षा करते हुए आप नीचे दिए कथन पढ़ सकते हैं।',
  'ui.who_said_what': 'किसने क्या कहा',
  'ui.statements': '{count} कथन',
  'ui.statements.one': '{count} कथन',
  'ui.answer_ready': 'उत्तर तैयार है।',
  'ui.welcome_title': 'यह कैसे काम करता है',
  'ui.welcome_1': 'अंग्रेज़ी या हिन्दी में पूछें, देवनागरी या रोमन लिपि में। उत्तर उसी भाषा में आता है जिसमें आप पूछते हैं।',
  'ui.welcome_2': 'उत्तर के हर कथन के साथ उस भाष्य का संदर्भ होता है जिससे वह लिया गया है।',
  'ui.welcome_3': 'जब पुस्तकालय में उत्तर नहीं होता, तो पृष्ठ अनुमान लगाने के बजाय यही बताता है।',

  'stage.understand': 'प्रश्न को समझा जा रहा है',
  'stage.search': 'पुस्तकालय में खोज हो रही है',
  'stage.search.done': '{count} अंश मिले',
  'stage.search.done.one': '{count} अंश मिला',
  'stage.select': 'अंश चुने जा रहे हैं',
  'stage.select.done': '{count} अंश चुने गए',
  'stage.select.done.one': '{count} अंश चुना गया',
  'stage.plan': 'प्रश्न को भागों में बाँटा जा रहा है',
  'stage.plan.done': '{count} भागों में बाँटा गया',
  'stage.plan.done.one': '{count} भाग के रूप में रखा गया',
  'stage.read': 'भाष्य पढ़े जा रहे हैं',
  'stage.read.done': '{count} भाष्य पढ़े गए',
  'stage.read.done.one': '{count} भाष्य पढ़ा गया',
  'stage.write': 'उत्तर लिखा जा रहा है',
  'stage.check': 'जाँच हो रही है',
  'stage.check.done': '{count} बिन्दुओं की जाँच हुई',
  'stage.check.done.one': '{count} बिन्दु की जाँच हुई',
  'stage.gap': 'एक बार और देखा जा रहा है',
  'stage.summary': 'उत्तर का सार लिखा जा रहा है',
  'stage.unknown': 'काम चल रहा है',

  'error.generic': 'कुछ गड़बड़ हो गई। कृपया फिर से प्रयास करें।',
  'error.network': 'संपर्क टूट गया। कृपया फिर से प्रयास करें।',
  'mode.off': 'सेवा अभी रुकी हुई है। कृपया बाद में प्रयास करें।',
  'limits.address_minute': 'एक साथ बहुत अधिक प्रश्न। कृपया एक मिनट रुककर फिर प्रयास करें।',
  'limits.session_minute': 'एक साथ बहुत अधिक प्रश्न। कृपया एक मिनट रुककर फिर प्रयास करें।',
  'limits.address_day': 'आज आप बहुत प्रश्न पूछ चुके हैं। कृपया कल फिर आएँ।',
  'report.failed': 'शिकायत अभी सहेजी नहीं जा सकी। कृपया बाद में फिर प्रयास करें।',
};

const TEXTS: Record<Lang, Texts> = { en: EN, hi: HI };

/** The keys of one language, for the tests that hold the two languages to the same keys. */
export function keysOf(lang: Lang): string[] {
  return Object.keys(TEXTS[lang]);
}

export function hasText(key: string, lang: Lang = 'en'): boolean {
  return key in TEXTS[lang];
}

/** The text for a key, with {name} filled from `values`. An unknown key shows the generic error.
 *  A count of exactly 1 takes the key's `.one` text where there is one: "Found 1 passage". */
export function t(key: string, values: Values = {}, lang: Lang = 'en'): string {
  const texts = TEXTS[lang];
  const one = values['count'] === 1 ? texts[`${key}.one`] : undefined;
  const text = one ?? texts[key] ?? texts['error.generic'] ?? key;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name]) : whole));
}

/** One progress line: the stage's text, and its count once the stage is done. */
export function stageText(line: StageLine, lang: Lang = 'en'): string {
  const key = line.messageKey ?? `stage.${line.stage}`;
  if (line.status === 'done' && line.count !== null && hasText(`${key}.done`, lang)) {
    return t(`${key}.done`, { count: line.count }, lang);
  }
  return hasText(key, lang) ? t(key, {}, lang) : t('stage.unknown', {}, lang);
}

/** A language code from the API as an HTML `lang` value, so a screen reader reads a Hindi answer
 *  with a Hindi voice under the English interface. Undefined for nothing, or for anything that
 *  is not a well-formed tag such as "hi", "en" or "hi-Latn". */
export function langTag(code: string | null | undefined): string | undefined {
  return typeof code === 'string' && /^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$/.test(code) ? code : undefined;
}

/** The interface language a visitor starts with: Hindi when the browser prefers it. */
export function startLanguage(saved: string | null, browser: readonly string[]): Lang {
  if (saved === 'en' || saved === 'hi') {
    return saved;
  }
  for (const tag of browser) {
    const base = tag.toLowerCase().split('-')[0];
    if (base === 'hi') {
      return 'hi';
    }
    if (base === 'en') {
      return 'en';
    }
  }
  return 'en';
}
