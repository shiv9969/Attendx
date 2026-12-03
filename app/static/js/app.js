(function () {
  var toggle = document.querySelector('.nav-toggle');
  var nav = document.querySelector('.nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      toggle.setAttribute('aria-expanded', nav.classList.toggle('open'));
    });
  }

  // Live attendance list on the teacher's session page (polls every 4 seconds).
  var table = document.getElementById('live');
  if (!table) return;
  var tbody = table.tBodies[0];
  var count = document.getElementById('count');
  var state = document.getElementById('state');
  var timer = setInterval(poll, 4000);

  function cell(text) {
    var td = document.createElement('td');
    td.textContent = text;  // textContent: never innerHTML with server data
    return td;
  }

  function poll() {
    fetch(table.dataset.url, { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        tbody.replaceChildren();
        data.students.forEach(function (s) {
          var tr = document.createElement('tr');
          tr.append(cell(s.name), cell(s.reg_no || '—'), cell(s.time));
          tbody.append(tr);
        });
        count.textContent = data.students.length;
        state.textContent = data.open ? 'open' : 'closed';
        state.className = 'pill ' + (data.open ? 'open' : 'closed');
        if (!data.open) clearInterval(timer);
      })
      .catch(function () { /* keep the last list and retry on the next tick */ });
  }
})();
