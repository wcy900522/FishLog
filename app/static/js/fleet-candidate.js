document.getElementById('fleet-candidate')?.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!localStorage.getItem('token')) {
    redirectToLogin('登录后提交船长资料');
    return;
  }
  const button = form.querySelector('button');
  const status = form.querySelector('[role="status"]');
  if (button.disabled) return;
  button.disabled = true;
  const data = Object.fromEntries(new FormData(form));
  if (!data.region_id) delete data.region_id;
  try {
    await apiFetch('/api/sea/operator-candidates', {method:'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    form.reset();
    status.textContent = '已提交，等待审核。';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
