// Build all three rounds from the published text, without a network request.
(() => {
  const lab = document.getElementById('challenge');
  if (!lab) return;
  const box = lab.querySelector('div');
  const sections = Array.from(document.querySelectorAll('.civics-body section[id^="part-"]'), part => ({
    title: part.querySelector('h2').textContent,
    excerpt: part.querySelector('p').textContent.trim().split(/(?<=[.!?])\s+(?=[A-Z])/).slice(0, 2).join(' '),
    href: '#' + part.id
  }));
  const shuffle = list => {
    const copy = [...list];
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  };
  const terms = text => [...new Set(text.match(/\b[a-z]{6,}\b/g) || [])];
  const candidates = sections.filter(s => terms(s.excerpt).length);
  if (sections.length < 3 || !candidates.length) return;
  function add(tag, text, action) {
    const el = document.createElement(tag);
    el.textContent = text;
    if (tag === 'button') {
      el.type = 'button';
      el.onclick = action;
    }
    if (tag === 'a') el.href = action;
    box.append(el);
    return el;
  }
  let rounds, score;
  function start() {
    score = 0;
    const gap = shuffle(candidates)[0];
    const rest = shuffle(sections.filter(s => s !== gap));
    const word = shuffle(terms(gap.excerpt))[0];
    const alternatives = shuffle(new Set(rest.flatMap(s => terms(s.excerpt)))).filter(w => w !== word);
    rounds = [
      ['Which heading goes with this passage?', rest[0].excerpt, rest[0], 'title'],
      ['Restore the missing word', gap.excerpt.replace(new RegExp('\\b' + word + '\\b', 'g'), '_____'), gap, null, word, alternatives],
      ['Which passage belongs under this heading?', rest[1].title, rest[1], 'excerpt']
    ];
    play(0);
  }
  function play(i) {
    const [prompt, clue, source, field, word, distractors] = rounds[i];
    const answer = word || source[field];
    const others = distractors || shuffle(sections.map(s => s[field]).filter(v => v !== answer));
    box.replaceChildren();
    add('small', 'Round ' + (i + 1) + ' of 3');
    add('h2', prompt);
    add('p', clue);
    for (const choice of shuffle([answer, ...others.slice(0, 2)])) {
      add('button', choice, () => {
        const correct = choice === answer;
        if (correct) score++;
        box.replaceChildren();
        add('h2', correct ? 'Correct!' : 'Here’s the match');
        add('strong', word || source.title);
        add('p', source.excerpt);
        add('a', 'Read the full section ↗', source.href);
        if (i < 2) add('button', 'Next round →', () => play(i + 1));
        else {
          add('h2', 'You scored ' + score + ' / 3');
          add('a', 'Next challenge →', lab.dataset.next);
          add('button', 'Play again', start);
        }
        box.focus();
      });
    }
    box.focus();
  }
  lab.hidden = false;
  add('button', 'Play three rounds →', start);
  if (location.hash === '#challenge') lab.scrollIntoView();
})();
