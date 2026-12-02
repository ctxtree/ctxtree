// Copy buttons: <div class="copy"><code>...</code><button>Copy</button></div>
document.querySelectorAll(".copy button").forEach(function (b) {
  b.addEventListener("click", function () {
    var text = b.parentNode.querySelector("code").textContent;
    var done = function () {
      b.textContent = "Copied";
      setTimeout(function () { b.textContent = "Copy"; }, 1500);
    };
    try {
      navigator.clipboard.writeText(text).then(done, function () {});
    } catch (e) {}
  });
});
