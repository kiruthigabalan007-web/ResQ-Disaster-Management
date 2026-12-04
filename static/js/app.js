document.addEventListener("click", function (event) {
  if (event.target.classList.contains("flash-close")) {
    const flash = event.target.closest(".flash");
    if (flash) flash.remove();
  }
});
