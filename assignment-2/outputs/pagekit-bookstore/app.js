/* 框架级交互：只切状态，不含业务逻辑；内容全部来自 window.PAGE */
(function () {
  var P = window.PAGE || {};
  document.querySelectorAll('.pillnav a').forEach(function (a) {
    a.addEventListener('click', function () {
      document.querySelectorAll('.pillnav a').forEach(function (x) { x.classList.remove('on'); });
      a.classList.add('on');
    });
  });
  document.querySelectorAll('.ricon').forEach(function (b) {
    b.addEventListener('click', function () {
      document.querySelectorAll('.ricon').forEach(function (x) { x.classList.remove('on'); });
      b.classList.add('on');
    });
  });
  document.querySelectorAll('.note').forEach(function (n) {
    n.addEventListener('click', function () { n.classList.toggle('done'); });
  });
})();
