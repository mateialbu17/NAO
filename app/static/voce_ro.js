// Vocea romaneasca a calibrarii: sunetul Google de pe laptop (aceeasi voce ca pe robot),
// cu vocea browserului ca rezerva. Folosita de ecranul elevului si de dashboard.
(function () {
    let el = null, nr = 0;
    const audio = () => (el = el || new Audio());
    function voceRomana() {
        const voci = (window.speechSynthesis && speechSynthesis.getVoices()) || [];
        return voci.find(v => /^ro/i.test(v.lang)) || null;
    }
    function browser(text) {
        if (!window.speechSynthesis) return;
        speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        const v = voceRomana();
        if (v) u.voice = v;
        u.lang = 'ro-RO'; u.rate = 0.95;
        speechSynthesis.speak(u);
    }
    // Safari / iPad: sunetul porneste doar dupa o atingere; o redare muta "deblocheaza" elementul
    function deblocheaza() {
        const a = audio();
        a.muted = true;
        a.src = 'data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQIAAAAAAA==';
        a.play().catch(() => {}).finally(() => { a.muted = false; });
        try { if (window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(' ')); } catch (e) { /* */ }
    }
    function spune(text, google) {
        const id = ++nr;
        if (!text) return;
        if (!google) { browser(text); return; }
        try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) { /* */ }
        let cazut = false;
        const rezerva = () => { if (id === nr && !cazut) { cazut = true; browser(text); } };
        const a = audio();
        a.muted = false;
        a.onerror = rezerva;
        a.src = '/api/ecran/voce?text=' + encodeURIComponent(text);
        const p = a.play();
        if (p && p.catch) p.catch(e => { if (!e || e.name !== 'AbortError') rezerva(); });
    }
    function opreste() {
        nr++;
        if (el) { try { el.pause(); } catch (e) { /* */ } }
        try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) { /* */ }
    }
    if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => {};
    window.VoceRO = { spune, deblocheaza, opreste, areVoceRomana: () => !!voceRomana() };
})();
