document.addEventListener('DOMContentLoaded', () => {
  const editForm = document.getElementById('workspaceEditForm');
  if (editForm) {
    const alertBox = document.getElementById('workspaceEditAlert');
    const spinner = document.getElementById('workspaceEditSpinner');
    editForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      alertBox.classList.add('d-none');
      if (spinner) spinner.classList.remove('d-none');
      const formData = new FormData(editForm);
      const endpoint = editForm.getAttribute('action');
      try {
        const response = await fetch(endpoint, {
          method: 'POST',
          body: formData,
          headers: { Accept: 'application/json' },
          credentials: 'same-origin',
        });
        const data = await response.json();
        if (!response.ok || data.status !== 'ok') {
          throw new Error(data.message || 'Unable to save changes');
        }
        alertBox.className = 'alert alert-success mb-0';
        alertBox.textContent = editForm.dataset.successText || 'Saved successfully. Reloading...';
        alertBox.classList.remove('d-none');
        setTimeout(() => window.location.reload(), 800);
      } catch (err) {
        alertBox.className = 'alert alert-danger mb-0';
        alertBox.textContent = err.message || 'Unable to save changes';
        alertBox.classList.remove('d-none');
      } finally {
        if (spinner) spinner.classList.add('d-none');
      }
    });
  }

  const payBtn = document.getElementById('paymentConfirmBtn');
  if (payBtn) {
    const payAlert = document.getElementById('paymentConfirmAlert');
    payBtn.addEventListener('click', async (e) => {
      e.preventDefault();
      payAlert.classList.add('d-none');
      const originalText = payBtn.textContent;
      payBtn.disabled = true;
      payBtn.textContent = payBtn.dataset.workingText || 'Marking...';
      try {
        const response = await fetch(payBtn.dataset.endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ status: 'confirmed' }),
          credentials: 'same-origin',
        });
        const data = await response.json();
        if (!response.ok || data.status !== 'ok') {
          throw new Error(data.message || 'Unable to confirm payment');
        }
        payAlert.className = 'alert alert-success mb-0 py-1 px-2 small';
        payAlert.textContent = payBtn.dataset.successText || 'Marked paid. Reloading...';
        payAlert.classList.remove('d-none');
        setTimeout(() => window.location.reload(), 700);
      } catch (err) {
        payAlert.className = 'alert alert-danger mb-0 py-1 px-2 small';
        payAlert.textContent = err.message || 'Error';
        payAlert.classList.remove('d-none');
        payBtn.disabled = false;
        payBtn.textContent = originalText;
      }
    });
  }
});
