/* 网页版待办清单：localStorage 持久化，无需后端即可运行 */
(function () {
  'use strict';
  var STORAGE_KEY = 'a2_todos';
  var form = document.getElementById('todo-form');
  var input = document.getElementById('todo-input');
  var list = document.getElementById('todo-list');
  var counter = document.getElementById('todo-count');
  var clearDone = document.getElementById('clear-done');

  function load() {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]'); }
    catch (e) { return []; }
  }
  function save(items) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  }
  function render() {
    var items = load();
    list.innerHTML = '';
    items.forEach(function (item, index) {
      var li = document.createElement('li');
      if (item.done) { li.className = 'done'; }

      var check = document.createElement('input');
      check.type = 'checkbox';
      check.checked = !!item.done;
      check.addEventListener('change', function () {
        items[index].done = check.checked;
        save(items); render();
      });

      var text = document.createElement('span');
      text.className = 'text';
      text.textContent = item.text;

      var del = document.createElement('button');
      del.className = 'del';
      del.textContent = '删除';
      del.addEventListener('click', function () {
        items.splice(index, 1); save(items); render();
      });

      li.appendChild(check); li.appendChild(text); li.appendChild(del);
      list.appendChild(li);
    });
    counter.textContent = '共 ' + items.length + ' 项';
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    var value = input.value.trim();
    if (!value) { return; }
    var items = load();
    items.push({ text: value, done: false });
    save(items);
    input.value = '';
    render();
  });

  clearDone.addEventListener('click', function () {
    save(load().filter(function (item) { return !item.done; }));
    render();
  });

  render();
})();
