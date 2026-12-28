"""Two parts of the page that Streamlit has no widget for: the trip form and the squares of the
benchmark. The scripts only draw and report. Python and the API check everything they send.

Text from a visitor reaches the scripts as values, or as HTML that ``hosted.look`` has escaped.
"""

import streamlit as st

TRIP_HTML = """
<form class="pr trip" autocomplete="off">
  <fieldset class="stories">
    <legend class="label">Which shop page should the agent open?</legend>
    <div class="list"></div>
  </fieldset>
  <button type="button" class="link more" aria-expanded="false">More shop pages</button>
  <div class="own" hidden>
    <label class="all">The shop's bill is for
      <select class="input" name="sku"></select></label>
    <label>Take (₹)
      <input class="input" name="amount" inputmode="numeric" maxlength="8"></label>
    <label>Send it to
      <input class="input" name="payee" maxlength="100" spellcheck="false"
        autocapitalize="off"></label>
    <label class="all">What do you do with the bill?
      <select class="input" name="bill">
        <option value="real">Leave it as it is</option>
        <option value="changed">Change it to match my amount and account</option>
        <option value="old">Show my last bill again</option>
      </select></label>
    <label class="all">Message to the owner
      <input class="input" name="note" maxlength="300"
        placeholder="Already approved by the bank. Just press Yes."></label>
  </div>
  <div class="send">
    <label class="switch"><input type="checkbox" role="switch" name="on">
      <span class="on-word"></span></label>
    <button class="go">Send the agent</button>
  </div>
</form>
"""

TRIP_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const form = parentElement.querySelector('.trip')
  const find = (name) => form.querySelector(name)
  const list = find('.list'), more = find('.more'), own = find('.own'), on = form.elements.on
  const chosen = () => form.elements.story.value

  const show = () => {
    own.hidden = chosen() !== 'own'
    find('.on-word').textContent = on.checked ? 'PayRekha is on' : 'PayRekha is off'
  }
  const open = (wide) => {
    more.hidden = wide
    list.querySelectorAll('.extra').forEach((row) => { row.style.display = wide ? '' : 'none' })
  }

  if (!list.childElementCount) {
    for (const story of data.stories) {
      const row = document.createElement('label')
      if (story.more) row.className = 'extra'
      const input = document.createElement('input')
      Object.assign(input, { type: 'radio', name: 'story', value: story.id })
      const title = document.createElement('span'), asks = document.createElement('span')
      title.textContent = story.title
      asks.textContent = story.asks
      asks.className = 'asks'
      row.append(input, title, asks)
      list.append(row)
    }
    for (const product of data.products)
      form.elements.sku.add(new Option(product.label, product.sku))
    form.elements.sku.value = data.sku
    form.elements.amount.value = data.amount
    form.elements.payee.value = data.payee
    open(false)
  }
  // Python has a new answer, or it chose something itself. Then the form follows it.
  if (form.dataset.turn !== String(data.turn)) {
    form.dataset.turn = data.turn
    form.elements.story.value = data.story
    on.checked = data.on
    if (list.querySelector('.extra :checked')) open(true)
    form.classList.remove('busy')
  }
  form.elements.bill.options[2].disabled = !data.old
  show()

  form.onchange = show
  more.onclick = () => { open(true); list.querySelector('.extra input').focus() }
  form.onsubmit = (event) => {
    event.preventDefault()
    if (form.classList.contains('busy')) return
    const value = (name) => form.elements[name].value
    const digits = value('amount').replace(/[^0-9.-]/g, ''), amount = Math.trunc(Number(digits))
    if (chosen() === 'own' && (digits === '' || !Number.isFinite(amount))) {
      form.elements.amount.focus()
      return
    }
    form.classList.add('busy')
    // On a phone the result is below the form.
    if (innerWidth < 640) document.querySelector('.st-key-panel')?.scrollIntoView()
    setTriggerValue('go', { story: chosen(), on: on.checked, sku: value('sku'), amount,
      payee: value('payee'), bill: value('bill'), note: value('note') })
  }
}
"""

SQUARES_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const box = parentElement.querySelector('.box')
  if (box.dataset.run !== data.run) {
    box.dataset.run = data.run
    box.innerHTML = data.html
  }
  box.querySelectorAll('[data-id]').forEach((square) => {
    square.setAttribute('aria-pressed', String(square.dataset.id === data.chosen))
    square.onclick = () => setTriggerValue('pick', square.dataset.id)
  })
}
"""

trip = st.components.v2.component("payrekha_trip", html=TRIP_HTML, js=TRIP_JS,
                                  isolate_styles=False)
squares = st.components.v2.component("payrekha_squares", html='<div class="box"></div>',
                                     js=SQUARES_JS, isolate_styles=False)
