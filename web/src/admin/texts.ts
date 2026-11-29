// The admin screens' texts, by key. English for now: the screens serve a small committee, and a
// Hindi column can join later in this same shape. Kept apart from the chat page's strings.ts.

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
  'admin.empty': 'Nothing here.',
  'admin.more': 'Load more',
  'admin.loading': 'Loading',
  'admin.reports_count': '{count} reports',
  'admin.no_answer': 'asked before answers were kept',
  'admin.pick': 'Choose an item to read it with its sources.',
  'admin.back': 'Back to the list',
  'admin.status.draft': 'Draft',
  'admin.status.reported': 'Reported',
  'admin.status.approved': 'Approved',
  'admin.status.retired': 'Retired',
  'admin.asked': 'Asked {at}',
  'admin.answer': 'The answer',
  'admin.no_shown_answer': 'This answer was given before answers were kept, so it cannot be shown or approved.',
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

  'admin.unauthorized': 'The token was not accepted.',
  'admin.not_found': 'This item no longer exists.',
  'admin.wrong_status': 'This action does not fit the item as it is now. Reload it.',
  'admin.bad_request': 'The request was not accepted. Check the note or the reason.',
  'admin.store_down': 'The review store cannot be reached just now. Try again later.',
  'limits.address_minute': 'Too many requests at once. Please wait a minute.',
  'error.network': 'The connection was lost. Please try again.',
  'error.generic': 'Something went wrong. Please try again.',

  'numbers.window': 'Window',
  'numbers.days': '{days} days',
  'numbers.generated': 'As of {at}',
  'numbers.questions': 'Questions',
  'numbers.cost': 'Cost',
  'numbers.declined': 'Declined',
  'numbers.cost_chart': 'Cost per day, US dollars',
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
};

export function at(key: string, values: Record<string, string | number> = {}): string {
  const text = EN[key] ?? EN['error.generic'] ?? key;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name]) : whole));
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
