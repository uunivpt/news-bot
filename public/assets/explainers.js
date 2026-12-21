// Progressive enhancement. Keep every guide and section link in the initial HTML.
(() => {
  const root = document.querySelector('.civics-index');
  if (!root) return;
  const filter = root.querySelector('.civics-search');
  const input = filter.querySelector('input');
  const result = filter.querySelector('[role=status]');
  const normalize = value => value.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const featured = root.querySelector('.civics-feature');
  const lead = normalize(featured.textContent);
  const groups = Array.from(root.querySelectorAll('.civics-topics a'), link => {
    const section = document.getElementById(link.hash.slice(1));
    const topic = section.querySelector('h2').textContent;
    const guides = Array.from(section.querySelectorAll('article'), card => ({
      card, text: normalize(topic + ' ' + card.textContent)
    }));
    return {section, link, guides};
  });
  function search() {
    const terms = normalize(input.value).split(' ').filter(Boolean);
    const matches = text => terms.every(term => text.includes(term));
    featured.hidden = !matches(lead);
    let count = featured.hidden ? 0 : 1;
    for (const {section, link, guides} of groups) {
      let visible = 0;
      for (const {card, text} of guides) {
        card.hidden = !matches(text);
        if (!card.hidden) visible++;
      }
      section.hidden = link.hidden = !visible;
      count += visible;
    }
    result.textContent = !terms.length ? '' : count
      ? count + (count === 1 ? ' guide found' : ' guides found')
      : 'No matching guides. Try a shorter search or clear the field.';
  }
  filter.hidden = false;
  input.addEventListener('input', search);
  window.addEventListener('pageshow', search);
  search();
})();
