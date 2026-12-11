document.addEventListener("DOMContentLoaded", () => {
  const year = document.getElementById("year");
  if (year) year.textContent = new Date().getFullYear();

  document.querySelectorAll(".alert").forEach((alert) => {
    window.setTimeout(() => {
      if (alert.isConnected) {
        alert.style.opacity = "0";
        window.setTimeout(() => alert.remove(), 250);
      }
    }, 6000);
  });

  const fileInput = document.querySelector('input[type="file"]');
  if (fileInput) {
    fileInput.addEventListener("change", () => {
      const file = fileInput.files && fileInput.files[0];
      if (file && file.size > 5 * 1024 * 1024) {
        alert("Please choose an image smaller than 5 MB.");
        fileInput.value = "";
      }
    });
  }
});
