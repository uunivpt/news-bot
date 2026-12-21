(() => {
  const lab = document.getElementById('vote-lab');
  const yes = lab.querySelector('#votes-yes');
  const no = lab.querySelector('#votes-no');
  const seats = lab.querySelector('.vote-seats');
  const out = (id, value) => { document.getElementById(id).textContent = value; };
  for (let i = 0; i < 99; i++) seats.append(document.createElement('i'));

  function update() {
    const y = Number(yes.value);
    no.max = 99 - y;
    const n = Number(no.value);
    const votes = y + n;
    const simple = Math.floor(votes / 2) + 1;
    const special = Math.ceil(2 * votes / 3);
    const required = Math.max(51, special);
    out('vote-yes-count', y);
    out('vote-no-count', n);
    out('vote-abstain', 99 - votes);
    out('vote-count', votes + ' votes cast');
    out('ordinary-result', !votes ? 'No votes cast' : y === n ? 'Casting vote needed' : y > n ? 'Passes' : 'Fails');
    out('ordinary-rule', !votes ? 'Move a slider to start voting.' : y === n ?
      'The chair breaks the tie.' : simple + ' yes votes needed for a majority of ' + votes + '.');
    out('amend-result', y >= required ? 'Passes' : 'Fails');
    out('amend-rule', 'Needs ' + required + ' yes votes. Both thresholds apply — 51 of 100 and two-thirds of ' + votes + ' (' + special + ').');
    Array.from(seats.children).forEach((seat, i) => {
      seat.className = i < y ? 'aye' : i < votes ? 'nay' : '';
    });
    lab.querySelector('#vote-switch').disabled = n === 0;
  }
  function scenario(y, n) {
    yes.value = y;
    no.max = 99 - y;
    no.value = n;
    update();
  }
  lab.addEventListener('input', update);
  lab.querySelector('#vote-switch').onclick = () => scenario(+yes.value, +no.value - 1);
  lab.querySelector('#vote-reset').onclick = () => scenario(60, 31);
  lab.querySelector('#vote-tie').onclick = () => scenario(45, 45);
  lab.querySelector('#vote-floor').onclick = () => scenario(50, 10);
  scenario(60, 31);
  lab.hidden = false;
  if (location.hash === '#vote-lab') lab.scrollIntoView();
})();
