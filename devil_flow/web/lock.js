// The phone's lock (lock.py). `make` sets one up on this phone, `answer` lets it sign a question. Both ask for the
// fingerprint, face or PIN, and fail with a NotAllowedError when the person closes that.
const phoneLock = {
  can: () => !!window.PublicKeyCredential,
  bytes: t => Uint8Array.from(atob(t.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0)),
  text: b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''),
  async make(o) {
    const ids = o.excludeCredentials.map(k => ({...k, id: this.bytes(k.id)}));
    const c = await navigator.credentials.create({publicKey: {...o, challenge: this.bytes(o.challenge), user: {...o.user, id: this.bytes(o.user.id)}, excludeCredentials: ids}});
    const r = c.response;
    return {id: this.text(c.rawId), key: this.text(r.getPublicKey()), client: this.text(r.clientDataJSON), auth: this.text(r.getAuthenticatorData())};
  },
  async answer(o) {
    const c = await navigator.credentials.get({publicKey: {...o, challenge: this.bytes(o.challenge), allowCredentials: o.allowCredentials.map(k => ({...k, id: this.bytes(k.id)}))}});
    const r = c.response;
    return {id: this.text(c.rawId), client: this.text(r.clientDataJSON), auth: this.text(r.authenticatorData), signature: this.text(r.signature)};
  },
};
