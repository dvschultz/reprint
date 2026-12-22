const films = [...document.querySelectorAll("#films li a")];
const player = document.getElementById("player");
const play = document.getElementById("play");
const poster = document.getElementById("poster");
films[0].dataset.image = poster.src;

function selectFilm(film) {
  const title = film.querySelector("span:nth-child(2)").innerText.split("\n").join(" ");
  films.forEach((link) => link.removeAttribute("aria-current"));
  film.setAttribute("aria-current", "true");
  document.getElementById("external").href = play.href = film.href;
  document.getElementById("credit").textContent = film.dataset.credit;
  play.setAttribute("aria-label", "Play " + title);
  poster.src = film.dataset.image;
  player.replaceChildren(play);
}
films.forEach((film) =>
  film.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectFilm(film);
    if (player.getBoundingClientRect().top < 0) player.scrollIntoView({ block: "start" });
  }),
);
play.addEventListener("click", (event) => {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const frame = document.createElement("iframe");
  frame.src = "https://player.vimeo.com/video/" + play.pathname.slice(1) + "?dnt=1&autoplay=1";
  frame.title = play.getAttribute("aria-label");
  frame.allow = "autoplay; fullscreen; picture-in-picture";
  frame.allowFullscreen = true;
  player.replaceChildren(frame);
  frame.focus();
});
