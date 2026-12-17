/* Shared OTP step used by the student login and student registration pages. */
let otpChannel = null, otpIdentifier = null;

async function sendOtp(channel, identifier) {
  const r = await api('/api/otp/request', { method: 'POST', body: { channel, identifier } });
  otpChannel = channel; otpIdentifier = identifier;
  document.getElementById('stepStart').classList.add('d-none');
  document.getElementById('otpStep').classList.remove('d-none');
  document.getElementById('otpTarget').textContent = identifier;
  const demo = document.getElementById('demoBox');
  if (r.demo) {
    demo.classList.remove('d-none');
    document.getElementById('demoOtp').textContent = r.demo_otp;
  } else {
    demo.classList.add('d-none');
    toast(r.message, 'info');
  }
  document.getElementById('otpInput').value = '';
  document.getElementById('otpInput').focus();
}

document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('otpForm');
  if (!form) return;
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const btn = form.querySelector('button[type=submit]');
    await act(btn, async () => {
      const r = await api('/api/otp/verify', { method: 'POST',
        body: { channel: otpChannel, identifier: otpIdentifier, otp: document.getElementById('otpInput').value.trim() } });
      location.href = r.redirect;
    });
  });
  document.getElementById('resendOtp').addEventListener('click', e => act(e.target, async () => {
    await sendOtp(otpChannel, otpIdentifier); toast('A new OTP was generated.', 'info');
  }));
  document.getElementById('changeId').addEventListener('click', () => {
    document.getElementById('otpStep').classList.add('d-none');
    document.getElementById('stepStart').classList.remove('d-none');
  });
});
