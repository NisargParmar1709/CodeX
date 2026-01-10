document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('vendorContactForm');
  if (!form) return;

  const alertBox = document.getElementById('vendorContactAlert');
  const nameDisplay = document.getElementById('vendorNameDisplay');
  const emailDisplay = document.getElementById('vendorEmailDisplay');
  const phoneDisplay = document.getElementById('vendorPhoneDisplay');

  const successMessage = form.dataset.success || 'Contact saved successfully';
  const failureMessage = form.dataset.failure || 'Error saving contact';
  const notProvided = form.dataset.notProvided || 'Not provided';

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (alertBox) alertBox.classList.add('d-none');

    const endpoint = form.dataset.endpoint;
    const formData = new URLSearchParams();
    formData.append('vendor_gst', (form.vendor_gst.value || '').trim());
    formData.append('vendor_name', (form.vendor_name.value || '').trim());
    formData.append('vendor_email', (form.vendor_email.value || '').trim());
    formData.append('vendor_phone', (form.vendor_phone.value || '').trim());
    if (form.csrf_token) {
      formData.append('csrf_token', form.csrf_token.value);
    }

    try {
      const resp = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
          ...(form.csrf_token ? { 'X-CSRFToken': form.csrf_token.value } : {}),
        },
        body: formData.toString(),
      });
      const result = await resp.json();
      if (!resp.ok || result.status !== 'ok') {
        throw new Error(result.message || failureMessage);
      }
      if (alertBox) {
        alertBox.textContent = successMessage;
        alertBox.className = 'alert alert-success';
        alertBox.classList.remove('d-none');
      }
      const profile = result.profile || {};
      if (nameDisplay) nameDisplay.textContent = profile.vendor_name || notProvided;
      if (emailDisplay) emailDisplay.textContent = profile.vendor_email || notProvided;
      if (phoneDisplay) phoneDisplay.textContent = profile.vendor_phone || notProvided;
    } catch (err) {
      if (alertBox) {
        alertBox.textContent = err.message || failureMessage;
        alertBox.className = 'alert alert-danger';
        alertBox.classList.remove('d-none');
      }
    }
  });
});
