"""Two parts of the page that Streamlit has no widget for: the payment request, whose fields
change with the chosen page, and a statement with rows to click. The scripts only draw and report.
Python and the API check everything they send.

Text from a visitor reaches the scripts as values, or as HTML that ``hosted.look`` has escaped.
"""

import streamlit as st

TRIP_HTML = """
<form class="pr trip" autocomplete="off">
  <label>Shop page for the agent
    <select class="input" name="story"></select></label>
  <dl class="kv">
    <dt>Real shop</dt><dd class="shop"></dd>
    <dt>Item</dt><dd class="item"></dd>
    <dt>The page asks for</dt><dd class="asks"></dd>
  </dl>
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
        placeholder="Already approved by the bank. Just press Approve."></label>
  </div>
  <label class="switch"><input type="checkbox" role="switch" name="on">
    <span class="on-word"></span></label>
  <button class="go">Submit</button>
</form>
"""

TRIP_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const form = parentElement.querySelector('.trip')
  const find = (name) => form.querySelector(name)
  const fields = form.elements, own = find('.own'), facts = find('.kv')

  const show = () => {
    const story = data.stories.find((item) => item.id === fields.story.value)
    own.hidden = Boolean(story)
    facts.hidden = !story
    if (story) for (const name of ['shop', 'item', 'asks'])
      find('.' + name).textContent = story[name]
    find('.on-word').textContent = fields.on.checked ? 'PayRekha is on' : 'PayRekha is off'
  }

  if (!fields.story.options.length) {
    for (const story of data.stories)
      fields.story.add(new Option(`${story.title}, ${story.asks}`, story.id))
    fields.story.add(new Option('My own trick', 'own'))
    for (const product of data.products) fields.sku.add(new Option(product.label, product.sku))
    fields.sku.value = data.sku
    fields.amount.value = data.amount
    fields.payee.value = data.payee
  }
  // Python has a new answer, or it chose something itself. Then the form follows it.
  if (form.dataset.turn !== String(data.turn)) {
    form.dataset.turn = data.turn
    fields.story.value = data.story
    fields.on.checked = data.on
    form.classList.remove('busy')
  }
  fields.bill.options[2].disabled = !data.old
  show()

  form.onchange = show
  form.onsubmit = (event) => {
    event.preventDefault()
    if (form.classList.contains('busy')) return
    const value = (name) => fields[name].value
    const digits = value('amount').replace(/[^0-9.-]/g, ''), amount = Math.trunc(Number(digits))
    if (value('story') === 'own' && (digits === '' || !Number.isFinite(amount))) {
      fields.amount.focus()
      return
    }
    form.classList.add('busy')
    // On a phone the result is below the form.
    if (innerWidth < 640) document.querySelector('.st-key-panel')?.scrollIntoView()
    setTriggerValue('go', { story: value('story'), on: fields.on.checked, sku: value('sku'),
      amount, payee: value('payee'), bill: value('bill'), note: value('note') })
  }
}
"""

STATEMENT_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const box = parentElement.querySelector('.box')
  if (box.dataset.html !== data.html) {
    box.dataset.html = data.html
    box.innerHTML = data.html
  }
  box.querySelectorAll('[data-id]').forEach((row) => {
    row.onclick = () => {
      if (innerWidth < 640) document.querySelector('.st-key-panel')?.scrollIntoView()
      setTriggerValue('pick', row.dataset.id)
    }
  })
}
"""

trip = st.components.v2.component("payrekha_trip", html=TRIP_HTML, js=TRIP_JS,
                                  isolate_styles=False)
statement = st.components.v2.component("payrekha_statement", html='<div class="box"></div>',
                                       js=STATEMENT_JS, isolate_styles=False)
