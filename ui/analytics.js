// Counts visits and finished videos with Google Analytics, on the published site only. Nothing a visitor
// typed, uploaded or recorded is sent: only that the page was opened and that a video was made.
export default function ({ data }) {
  if (!location.hostname.endsWith('.streamlit.app')) return;
  if (!window.zooTag) {
    window.dataLayer = window.dataLayer || [];
    window.zooTag = function () { window.dataLayer.push(arguments); };
    // On Streamlit's cloud the app sits in a frame: report the address and referrer of the page around it.
    let referrer = document.referrer;
    try { referrer = window.parent.document.referrer; } catch (error) { /* another origin */ }
    window.zooTag('js', new Date());
    window.zooTag('config', data.id, { page_location: data.page, page_referrer: referrer, allow_google_signals: false, allow_ad_personalization_signals: false });
    const script = document.createElement('script');
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtag/js?id=${data.id}`;
    document.head.append(script);
    window.zooMade = null;
  }
  if (data.made && data.made !== window.zooMade) {
    window.zooMade = data.made;
    window.zooTag('event', 'video_created');
  }
}
