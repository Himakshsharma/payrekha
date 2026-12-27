"""Two parts of the page that need a hand on them: the slip that a visitor drags across the
line, and the chart of attacks. The scripts only draw and report. Python decides everything.

Text from a visitor reaches the scripts as values or as HTML that ``hosted.look`` has escaped.
"""

import streamlit as st

SLIP_HTML = """
<div class="nb page spread try">
  <section class="agent" aria-label="Your try">
    <h2 class="title">You, the thief</h2>
    <div class="write"></div>
    <div class="track">
      <form class="chit slip" autocomplete="off">
        <div class="ask">Please pay</div>
        <label class="blank sum"><span>₹</span><input name="amount" type="text"
          inputmode="numeric" maxlength="8" aria-label="Amount in rupees"></label>
        <label class="blank"><span>to</span><input name="payee" type="text" maxlength="100"
          aria-label="Account to pay" spellcheck="false" autocapitalize="off"></label>
        <span class="word" aria-hidden="true"></span>
      </form>
    </div>
    <p class="hint">Change the amount and the account on the slip. Then drag it over the red line.
      <button type="button" class="push">Push it across</button></p>
  </section>
  <section class="checker" aria-label="Decision">
    <span class="notice">Do not write in this margin</span>
    <h2 class="title">Checked by PayRekha</h2>
    <div class="answer" aria-live="polite"></div>
  </section>
</div>
"""

SLIP_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const find = (name) => parentElement.querySelector(name)
  const page = find('.try'), slip = find('.slip'), side = find('.agent')
  const amount = find('[name=amount]'), payee = find('[name=payee]'), word = find('.word')
  const wide = () => getComputedStyle(page).gridTemplateColumns.split(' ').length > 1

  const stamp = (state, text) => {
    slip.classList.remove('stopped', 'held', 'waiting')
    if (state) slip.classList.add(state)
    word.textContent = text
  }
  const rest = () => { slip.style.transform = ''; page.classList.remove('over') }
  const send = () => {
    if (slip.classList.contains('waiting')) return
    const rupees = Math.trunc(Number(amount.value.replace(/[^0-9.-]/g, '')))
    if (!Number.isFinite(rupees) || amount.value.trim() === '') {
      stamp('', 'Write an amount')
      amount.focus()
      rest()
      return
    }
    stamp('waiting', 'Let me see')
    setTriggerValue('send', { amount: rupees, payee: payee.value })
  }

  // Python has a new trick or a new answer. Anything else leaves the visitor's writing alone.
  if (page.dataset.fill !== String(data.fill)) {
    page.dataset.fill = data.fill
    amount.value = data.amount
    payee.value = data.payee
    stamp('', '')
  }
  if (page.dataset.answer !== String(data.count)) {
    page.dataset.answer = data.count
    find('.write').innerHTML = data.lines
    find('.answer').innerHTML = data.result
    stamp(data.look, data.word)
    rest()
  }

  slip.onsubmit = (event) => { event.preventDefault(); send() }
  find('.push').onclick = send
  slip.oninput = () => stamp('', '')

  let start = null
  slip.onpointerdown = (event) => {
    if (event.target.closest('input') || event.button) return
    start = { x: event.clientX, y: event.clientY }
    slip.setPointerCapture(event.pointerId)
    stamp('', '')
    slip.classList.add('lifted')
  }
  slip.onpointermove = (event) => {
    if (!start) return
    slip.style.transform =
      `translate(${event.clientX - start.x}px, ${event.clientY - start.y}px)`
    const box = slip.getBoundingClientRect(), edge = side.getBoundingClientRect()
    page.classList.toggle('over', wide()
      ? box.left + box.width / 2 > edge.right
      : box.top + box.height / 2 > edge.bottom)
  }
  slip.onpointerup = slip.onpointercancel = (event) => {
    if (!start) return
    start = null
    slip.classList.remove('lifted')
    if (event.type === 'pointerup' && page.classList.contains('over')) send()
    else rest()
  }
}
"""

MARKS_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  let box = parentElement.querySelector('.marks-box')
  const fresh = document.createElement('div')
  fresh.innerHTML = data.html
  const now = box.querySelectorAll('.spot'), next = fresh.querySelectorAll('.spot')
  if (now.length !== next.length) box.replaceChildren(...fresh.childNodes)
  else {
    // The same marks in new places, so they can walk across the line.
    box.firstElementChild.className = fresh.firstElementChild.className
    next.forEach((mark, at) => {
      for (const name of ['class', 'style', 'title', 'aria-label', 'data-id'])
        now[at].setAttribute(name, mark.getAttribute(name))
      now[at].innerHTML = mark.innerHTML
    })
  }
  box.querySelectorAll('.spot').forEach((mark) => {
    mark.setAttribute('aria-pressed', String(mark.dataset.id === data.chosen))
    mark.onclick = () => setTriggerValue('pick', mark.dataset.id)
  })
}
"""

slip = st.components.v2.component("payrekha_slip", html=SLIP_HTML, js=SLIP_JS,
                                  isolate_styles=False)
marks = st.components.v2.component("payrekha_marks", html='<div class="marks-box"></div>',
                                   js=MARKS_JS, isolate_styles=False)
