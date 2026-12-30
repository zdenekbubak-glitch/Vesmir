(() => {
  const url = new URL(location.href);
  if (url.origin !== 'https://kosmonovinky.cz' || url.pathname !== '/' || url.hash !== '#odber') return;
  try {
    if (sessionStorage.getItem('kn_analytics_test') === '1') return;
  } catch {
    return;
  }
  const keys = new Set([
    "facebook_newsletter_20270102_galaxie",
    "facebook_newsletter_20270109_webb",
    "facebook_newsletter_20270116_svetlo",
    "facebook_newsletter_20270123_draha",
    "facebook_newsletter_20270130_ramena",
    "facebook_newsletter_20270206_signaly",
    "facebook_newsletter_20270213_atmosfera",
    "facebook_newsletter_20270220_anteny"
]);
  const expected = {
    utm_source: 'facebook',
    utm_medium: 'social',
    utm_campaign: 'kosmonovinky',
    utm_term: 'newsletter',
  };
  const params = url.searchParams;
  const allowed = new Set([...Object.keys(expected), 'utm_content', 'fbclid']);
  let clickIdentifiers = 0;
  for (const name of params.keys()) {
    if (!allowed.has(name) || (name === 'fbclid' && ++clickIdentifiers > 1)) return;
  }
  // Only count occurrences: the click identifier does not enter the form.
  if (params.getAll('utm_content').length !== 1 ||
      Object.entries(expected).some(([key, value]) =>
        params.getAll(key).length !== 1 || params.get(key) !== value)) return;
  const key = params.get('utm_content');
  if (!keys.has(key)) return;
  const form = document.querySelector('#odber form.embeddable-buttondown-form');
  if (!form) return;
  for (const [name, value] of Object.entries({
    utm_source: 'facebook',
    utm_medium: 'social',
    utm_campaign: key,
  })) {
    const field = document.createElement('input');
    field.type = 'hidden';
    field.name = name;
    field.value = value;
    form.append(field);
  }
})();
