// Print page: open the print dialog once every page image has loaded.
"use strict";
document.getElementById("print-btn").addEventListener("click", () => window.print());
const imgs = [...document.images];
Promise.all(imgs.map((i) => (i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; }))))
  .then(() => setTimeout(() => window.print(), 300));
