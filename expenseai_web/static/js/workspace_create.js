document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('workspaceForm');
  if (!form) return;

  const alertBox = document.getElementById('workspaceAlert');
  const spinner = document.getElementById('submitSpinner');
  const endpoint = form.dataset.endpoint || form.getAttribute('action') || '/invoices/workspaces';
  const successPrefix = form.dataset.successPrefix || 'Workspace created. ID:';
  const successSuffix = form.dataset.successSuffix || 'Use this id during invoice upload.';
  const requiredMessage = form.dataset.requiredMessage || 'Name and contractor are required.';

  const showAlert = (message, variant = 'success') => {
    if (!alertBox) return;
    alertBox.textContent = message;
    alertBox.className = `alert alert-${variant}`;
    alertBox.classList.remove('d-none');
  };

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (alertBox) alertBox.classList.add('d-none');
    if (spinner) spinner.classList.remove('d-none');

    const payload = {
      name: form.name.value.trim(),
      contractor_name: form.contractor_name.value.trim(),
      contractor_gst: form.contractor_gst.value.trim() || null,
      contractor_email: form.contractor_email.value.trim() || null,
      contractor_phone: form.contractor_phone.value.trim() || null,
      quotation_amount: form.quotation_amount.value ? Number(form.quotation_amount.value) : null,
      payment_duration_days: form.payment_duration_days.value ? Number(form.payment_duration_days.value) : null,
      payment_cycle: form.payment_cycle.value.trim() || null,
      start_date: form.start_date.value || null,
      end_date: form.end_date.value || null,
      contract_details: form.contract_details.value.trim() || null,
      items: form.items.value.trim() ? form.items.value.split(',').map((v) => v.trim()).filter(Boolean) : [],
    };

    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok || result.status !== 'ok') {
        const message = result.message || response.statusText;
        showAlert(message, 'danger');
      } else {
        form.reset();
        showAlert(`${successPrefix} ${result.workspace.id}. ${successSuffix}`, 'success');
      }
    } catch (error) {
      showAlert(error.message || 'Request failed', 'danger');
    } finally {
      if (spinner) spinner.classList.add('d-none');
    }
  });
});
