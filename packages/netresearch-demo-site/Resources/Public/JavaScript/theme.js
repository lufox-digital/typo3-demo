// Shows the link to the top after the first screen. The scrolling itself is native:
// scroll-padding-top keeps targets clear of the sticky header.
const scrollTop = document.querySelector('.scroll-top');
if (scrollTop) {
    const update = () => scrollTop.classList.toggle('scroll-top-visible', window.scrollY > 300);
    window.addEventListener('scroll', update, { passive: true });
    update();
}
