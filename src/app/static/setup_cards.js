/* Durable setup proposals. All writes use a saved revision and never retry. */
(function () {
  "use strict";
  function node(tag, text, cls) {
    var el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function button(text, action) {
    var el = node("button", text); el.type = "button";
    el.addEventListener("click", action); return el;
  }
  function valueText(value) {
    if (value == null || value === "" || (Array.isArray(value) && !value.length)) return "Not set";
    if (typeof value === "boolean") return value ? "Yes" : "No";
    return Array.isArray(value) ? value.join(", ") : String(value);
  }
  var CONTACT_LABELS = {
    label: 'Field name', field_type: 'Format', options: 'Choices', required: 'Requirement',
    extraction_hint: 'What to look for in emails', probe_behaviour: 'When missing',
    durability: 'Expiry', recall_days: 'Reminder', valid_months: 'Expiry date', staff_can_see: 'Staff visibility'
  };
  var CONTACT_VALUES = {
    field_type: {text:'Text', number:'Number', date:'Date', dropdown:'Dropdown', bool:'Yes or no'},
    required: {true:'Required', false:'Optional'},
    probe_behaviour: {passive:'Never ask', probe_once:'Ask once', probe_persistent:'Ask up to three times'},
    durability: {once:'Does not expire', expires:'Expires'},
    staff_can_see: {true:'Visible to staff', false:'Private-detail access required'}
  };
  function contactValue(key, value) {
    if (value == null || value === '') return valueText(value);
    if (key === 'valid_months') return value === 0 ? 'Use the date entered' : value + (value === 1 ? ' month' : ' months') + ' after the date entered';
    if (key === 'recall_days') return value + (value === 1 ? ' day' : ' days') + ' before expiry';
    var options = CONTACT_VALUES[key];
    return options && Object.hasOwn(options, value) ? options[value] : valueText(value);
  }
  function contactUses(key, fields) {
    if (key === 'valid_months' || key === 'recall_days') return fields.durability === 'expires';
    if (key === 'options') return fields.field_type === 'dropdown';
    return true;
  }
  function diff(parent, change, includeNotes) {
    var before = change.review_before || change.before || {}, after = change.review_after || change.after || {};
    var contact = change.name === 'contact_field', added = contact && !change.before;
    var keys = contact ? Object.keys(CONTACT_LABELS) : Array.from(new Set(Object.keys(before).concat(Object.keys(after))));
    keys.forEach(function (key) {
      if (contact && !contactUses(key, after) && !contactUses(key, before)) return;
      if (JSON.stringify(before[key]) === JSON.stringify(after[key])) return;
      var label = contact ? CONTACT_LABELS[key] : LABELS[key] || key.replace(/_/g, " ");
      var prior = contact ? contactValue(key, before[key]) : valueText(before[key]);
      var next = contact ? contactValue(key, after[key]) : valueText(after[key]);
      if (added && (after[key] == null || after[key] === '' || (Array.isArray(after[key]) && !after[key].length))) return;
      parent.appendChild(node("p", label + ": " + (added ? next : prior + " \u2192 " + next)));
    });
    if (includeNotes !== false) (change.notes || []).forEach(function (note) { parent.appendChild(node("p", note)); });
  }
  function csrf() {
    var match = document.cookie.match(/(?:^|;\s*)bl_csrf=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }
  async function request(url, body) {
    var response = await (body && window.Blam8DeviceSync ? window.Blam8DeviceSync.request : fetch)(url, { method: body ? "POST" : "GET", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
      body: body ? JSON.stringify(body) : undefined });
    var data;
    try {
      data = await response.json();
    } catch (error) {
      throw new Error("The setup cards could not be loaded. Refresh the page to reconnect.");
    }
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The request could not be confirmed. Reload the cards.");
    return data;
  }
  var LABELS = { minutes: "Duration (minutes)", price: "Price", timing: "Timing", resource: "Resource", days: "Weekdays",
    count: "Capacity", at_once: "At once", rate_unit: "Rate unit", required: "Required", services: "Applies to services", remember: "Remember",
    recall_days: "Recall days", gate: "Blocks booking until verified", options: "Options (one per line)" };
  var CHOICES = { time: "Exact time", half: "Morning or afternoon", day: "Whole day", "true": "Yes", "false": "No" };

  function Panel(options) {
    var self = this;
    this.msgs = options.messages; this.form = options.form; this.onApplied = options.onApplied || function () {};
    this.data = { cards: [], views: {}, options: {} }; this.generation = 0; this.busy = false;
    this.mode = null; this.editing = false; this.waiting = false;
    this.groupPreviews = {};
    this.dots = node("div", null, "bc-setup-dots");
    this.tray = node("section", null, "bc-setup-tray"); this.tray.hidden = true;
    this.tray.setAttribute("aria-label", "Setup proposals");
    this.form.parentNode.insertBefore(this.tray, this.form);
    this.error = node("div", null, "bc-setup-error"); this.error.setAttribute("role", "status"); this.error.hidden = true;
    this.error.appendChild(this.errorText = node("span"));
    this.reloadButton=button("Reload cards", function () {
      if(window.Blam8DeviceSync && window.Blam8DeviceSync.hasConflict()){window.location.reload();return;}
      self.editing = false; self.load();
    });
    this.error.appendChild(this.reloadButton);
    this.form.parentNode.insertBefore(this.error, this.tray);
    this.observer = new MutationObserver(function () { self.place(); });
    this.observer.observe(this.msgs, { childList: true });
    this.load();
  }
  Panel.prototype.fail = function (message) {
    this.errorText.textContent = message;
    this.reloadButton.textContent = window.Blam8DeviceSync && window.Blam8DeviceSync.hasConflict() ? "Reload shared session" : "Reload cards";
    this.error.hidden = false;
  };
  Panel.prototype.place = function () {
    var bubbles = this.msgs.querySelectorAll('[data-bc-role="assistant"]');
    var last = bubbles[bubbles.length - 1];
    if (last && this.dots.parentNode !== last) {
      if (this.dots.parentNode) this.dots.parentNode.removeAttribute("data-bc-setup-host");
      last.appendChild(this.dots);
    }
    if (last) last.toggleAttribute("data-bc-setup-host", !!this.dots.childElementCount && !this.waiting);
    this.dots.hidden = this.waiting || !this.dots.childElementCount;
  };
  Panel.prototype.setWaiting = function (on) {
    this.waiting = on; this.tray.hidden = on || !this.mode; this.place();
  };
  // Whether a card's page is the one open now; its href may add an #anchor.
  Panel.prototype.onPage = function (page) {
    return ((this.data.views[page] || {}).href || "").split("#")[0] === window.location.pathname;
  };
  Panel.prototype.pending = function (mode) {
    var result = [], self = this;
    this.data.cards.forEach(function (card) {
      card.lines.forEach(function (line) {
        if (line.status !== "proposed" && line.status !== "held") return;
        if(window.Blam8GuidedSetup && window.Blam8GuidedSetup.active() && !window.Blam8GuidedSetup.matches(card,line))return;
        var here = self.onPage(card.page) || (window.Blam8GuidedSetup?.active() && window.Blam8GuidedSetup.matches(card,line));
        var held = line.status === "held" && !here;
        if ((mode === "held") === held) result.push({ card: card, line: line });
      });
    });
    return result;
  };
  Panel.prototype.load = async function () {
    var generation = ++this.generation;
    try {
      var data = await request("/concierge/setup-cards");
      if (generation !== this.generation) return;
      if (this.editing) { this.fail("Proposals may have changed. Finish or cancel this edit, then reload the cards."); return; }
      this.data = data; this.error.hidden = true; this.paint(); this.history();
    } catch (err) {
      if (generation === this.generation) {
        this.stale = true; this.fail(err.message); this.disable();
      }
    }
  };
  Panel.prototype.disable = function () {
    this.tray.querySelectorAll("button,input,select,textarea").forEach(function (el) { el.disabled = true; });
  };
  function recordGroups(lines) {
    const records=new Map();
    lines.forEach(function(line){
      const isType=line.name==='group';
      const label=(isType?line.fields.label:line.fields.kind) || 'Unnamed record type';
      const key=label.trim().toLowerCase();
      if(!records.has(key))records.set(key,{label:label,types:[],details:[]});
      const record=records.get(key);
      if(isType){record.label=label;record.types.push(line);}
      else record.details.push(line);
    });
    return records;
  }
  function recordCount(fields) {
    if(fields.cardinality==='one')return 'one per customer';
    if(fields.cardinality==='many' || fields.cardinality==='several')return 'several per customer';
    return '';
  }
  function fieldRequirement(fields) {
    return typeof fields.required==='boolean'?(fields.required?'required':'optional'):'';
  }
  function suffix(text) { return text?' ('+text+')':''; }
  function pendingRows(cards, box, page, kinds, heading, describe) {
    if (!box) return;
    var card = cards.find(function (item) { return item.page === page; });
    var lines = card ? card.lines.filter(function (line) {
      return kinds.includes(line.name) && ['held', 'proposed'].includes(line.status);
    }) : [];
    box.replaceChildren();
    box.hidden = !lines.length;
    if (!lines.length) return;
    box.appendChild(node('strong', heading));
    if(page==='dependants' && kinds.includes('group')){
      recordGroups(lines).forEach(function(record){
        const section=node('div',null,'mt-2');
        section.appendChild(node('strong',record.label));
        if(record.types.length)section.appendChild(node('span', suffix(recordCount(record.types[0].fields))));
        const list=node('ul',null,'list-disc pl-5');
        record.details.forEach(function(line){
          list.appendChild(node('li',line.fields.label+suffix(fieldRequirement(line.fields))));
        });
        section.appendChild(list);
        box.appendChild(section);
      });
    }else lines.forEach(function (line) {
      box.appendChild(node('p', describe ? describe(line.fields) : line.display));
    });
    box.appendChild(node('p', 'Pending review in the assistant.'));
  }
  function contactFieldSummary(fields) {
    var details = [fields.label];
    if (typeof fields.required === 'boolean') details.push(fields.required ? 'Required' : 'Optional');
    if (fields.probe_behaviour === 'passive') details.push('Never ask');
    if (fields.staff_can_see === false) details.push('Hidden from other staff');
    return details.join(' · ');
  }
  Panel.prototype.paint = function () {
    var self = this; this.stale = false; this.dots.replaceChildren();
    var guided=window.Blam8GuidedSetup&&window.Blam8GuidedSetup.active();
    if(guided)this.mode='suggested';
    ["suggested", "held"].forEach(function (mode) {
      var count = self.pending(mode).length;
      if (!count) return;
      var label = mode === "held" ? "Held" : "Suggested";
      var dot = button(String(count), function () {
        if (self.editing || self.busy) return;
        self.mode = self.mode === mode ? null : mode; self.paint();
      });
      dot.className = "bc-setup-dot " + mode;
      dot.setAttribute("aria-label", label + " (" + count + ")");
      dot.setAttribute("aria-expanded", self.mode === mode ? "true" : "false"); dot.title = label;
      self.dots.appendChild(dot);
    });
    if (this.mode && !this.pending(this.mode).length) this.mode = null;
    this.tray.replaceChildren(); this.tray.hidden = !this.mode || this.waiting;
    if (this.mode) this.paintTray();
    var progressForm=document.querySelector('#progress-picker[data-phase="review"] [data-progress-view]');
    if(progressForm){
      progressForm.replaceChildren();
      const group=this.pending('suggested').filter(item=>item.card.page==='crm_settings');
      const stages=this.data.views.crm_settings;
      if(group.length && stages){
        const first=group[0].line;
        progressForm.appendChild(node('h2',first.name==='stage'?'Pipeline stages':'Follow-up reminders'));
        const box=node('div',null,'record-options record-options-card');
        group.forEach(function(item){
          const field=item.line.fields;
          const label=node('label');
          const toggle=node('input');toggle.type='checkbox';toggle.checked=true;
          toggle.disabled=true;
          label.className='guided-proposed-row';
          label.append(toggle,field.name || 'Flag after '+field.value+' days without activity');
          box.appendChild(label);
        });
        progressForm.append(box,node('p','Proposed changes. Review them before saving.'));
        const apply=this.tray.querySelector('.bc-setup-accept');
        if(apply)progressForm.appendChild(button('Accept changes',()=>apply.click()));
      }else{
        const native=document.getElementById('native-crm-settings');
        const quiet=window.Blam8GuidedSetup.currentStop().includes('quiet_days');
        progressForm.appendChild(node('h2',quiet?'Follow-up reminders':'Pipeline stages'));
        const values=quiet?[native.querySelector('[name=quiet_days]')?.value]:Array.from(native.querySelectorAll('[data-stage-row] [name=name]'),input=>input.value);
        values.filter(Boolean).forEach(value=>progressForm.appendChild(node('p',quiet?'Flag after '+value+' days without activity':value)));
      }
    }
    pendingRows(this.data.cards, document.querySelector('[data-pending-contact-fields]'), 'crm_fields', ['contact_field'], 'Suggested contact fields', contactFieldSummary);
    pendingRows(this.data.cards, document.querySelector('[data-pending-stages]'), 'crm_settings', ['stage'], 'Suggested pipeline stages', function(fields){
      return [fields.name, fields.stage_type].filter(Boolean).join(' · ');
    });
    document.querySelectorAll('[data-pending-rows]').forEach(function(box){
      var editor=box.closest('[data-guided-editor]');
      if(editor)pendingRows(self.data.cards, box, editor.dataset.guidedEditor, box.dataset.pendingRows.split(' '), 'Suggested changes');
    });
    this.place();
    if(guided) this.dots.hidden=true;
    if(guided)window.Blam8GuidedSetup.project(this.data);
  };
  Panel.prototype.paintTray = function () {
    var self = this, items = this.pending(this.mode), heading = this.mode === "held" ? "Held" : "Suggested";
    var header = node("div", null, "bc-setup-heading");
    header.appendChild(node("strong", heading + " · " + items.length + " pending"));
    if(!(window.Blam8GuidedSetup&&window.Blam8GuidedSetup.active()))header.appendChild(button("Close", function () { self.mode = null; self.editing = false; self.paint(); }));
    this.tray.appendChild(header);
    var byPage = {};
    items.forEach(function (item) { (byPage[item.card.page] || (byPage[item.card.page] = [])).push(item); });
    Object.keys(byPage).forEach(function (page) {
      var view = self.data.views[page], group = byPage[page], card = group[0].card;
      var section = node("section");
      var title = node("div", null, "bc-setup-heading"); title.appendChild(node("strong", view.label));
      var all = view.all;
      // Use the page preview only when every pending line is visible.
      var allIDs = card.lines.filter(function (l) { return l.status === "proposed" || l.status === "held"; }).map(function (l) { return l.id; });
      var guided=window.Blam8GuidedSetup&&window.Blam8GuidedSetup.active();
      var visible=group.map(function(item){return item.line.id;});
      var groupPreview=allIDs.length===visible.length&&all&&!all.error?all:null;
      var rowPreview=view.rows[group[0].line.id];
      var version=view.settings_version || (all&&!all.error?all.settings_version:rowPreview&&rowPreview.settings_version);
      var needsReview=guided && window.Blam8GuidedSetup.outdated(card,version);
      var syncing=guided && window.Blam8GuidedSetup.recordReviewChanged(card,version);
      var sharedError=null;
      if(syncing){
        title.appendChild(node('p','Updating the record suggestions…'));
      }else if(needsReview){
        title.appendChild(button('Review current difference',window.Blam8GuidedSetup.reviewDifference));
      }else if(guided&&!groupPreview&&group.length===1&&rowPreview&&!rowPreview.error){
        groupPreview=rowPreview;
      }else if(guided&&allIDs.length!==group.length&&group.length>1){
        var key=card.id+':'+card.revision+':'+version+':'+visible.join(',');
        var cached=self.groupPreviews[key];
        if(!cached){self.groupPreviews[key]={loading:true};request('/concierge/setup-cards/'+card.page+'/preview',{
          revision:card.revision,ids:visible}).then(function(preview){self.groupPreviews[key]=preview;if(!self.editing)self.paint();})
          .catch(function(err){self.groupPreviews[key]={error:err.message};if(!self.editing)self.paint();});}
        else if(!cached.loading&&!cached.error)groupPreview=cached;
        else if(cached.error)sharedError=cached.error;
      }else if(guided&&!groupPreview&&all&&all.error){
        sharedError=all.error;
      }
      if(sharedError)title.appendChild(node('p',sharedError,'bc-setup-problem'));
      section.appendChild(title);
      var canAccept = !syncing && !needsReview && self.mode === "suggested" && groupPreview;
      function paintRow(line, record){
        return self.paintLine({card:card,line:line}, view, guided || !!canAccept, groupPreview, sharedError, record);
      }
      const recordBatch=guided && page==='dependants' && group.every(item=>['group','field'].includes(item.line.name));
      if(recordBatch){
        recordGroups(group.map(item=>item.line)).forEach(function(record){
          const block=node('section',null,'bc-setup-record');
          block.setAttribute('aria-label',record.label);
          if(!record.types.length)block.appendChild(node('strong',record.label));
          record.types.concat(record.details).forEach(line=>block.appendChild(paintRow(line,true)));
          section.appendChild(block);
        });
      }else group.forEach(item=>section.appendChild(paintRow(item.line,false)));
      if (canAccept) {
        const apply=button("Accept changes", function () { self.accept(card, visible, groupPreview); });
        apply.className='bc-setup-accept';
        if(groupPreview.initial_invoice){
          const first=groupPreview.initial_invoice;
          const notes=node('div',null,'bc-setup-line');
          notes.appendChild(node('strong','First invoice settings'));
          notes.appendChild(node('p','These settings will be saved with your deposit choices.'));
          const labels={default_quote_valid_days:'Quote validity (days)',payment_terms:'Payment terms',
            show_business_details:'Show business details',show_payment_terms:'Show payment terms',
            show_vat:'Show VAT',vat_rate:'VAT rate (%)'};
          Object.entries(first).forEach(([key,value])=>notes.appendChild(node('p',labels[key]+': '+valueText(value))));
          const label=node('label'), consent=node('input');
          consent.type='checkbox';apply.disabled=true;
          consent.onchange=()=>{apply.disabled=!consent.checked;};
          label.append(consent,' Use these invoice settings');
          notes.appendChild(label);
          section.appendChild(notes);
        }
        section.appendChild(apply);
      }
      self.tray.appendChild(section);
    });
  };
  Panel.prototype.paintLine = function (item, view, hasGroupAccept, groupPreview, sharedError, record) {
    var self = this, line = item.line, card = item.card, row = node("article", null, "bc-setup-line");
    row.dataset.lineId = line.id;
    var preview = view.rows[line.id], effective = preview && !preview.error ? preview.changes[0] : null;
    if(groupPreview)effective=groupPreview.changes.find(function(v){return v.id===line.id;})||effective;
    if (!effective && view.all && !view.all.error) effective = view.all.changes.find(function (v) { return v.id === line.id; });
    if(record){
      const fields=effective?effective.fields:line.fields;
      const isType=line.name==='group';
      row.classList.add(isType?'bc-setup-type':'bc-setup-field');
      const title=node('p');
      title.appendChild(node('strong',fields.label || (isType?'Unnamed record type':'Unnamed field')));
      title.appendChild(node('span',suffix(isType?recordCount(fields):fieldRequirement(fields))));
      row.appendChild(title);
      if(!effective){
        const detail=node('details');
        detail.appendChild(node('summary','Proposed settings'));
        detail.appendChild(node('p',line.display));
        row.appendChild(detail);
      }
    }else if(card.page==='crm_settings' && document.querySelector('#progress-picker[data-phase="review"]')){
      const fields=effective?.fields || line.fields;
      const label=node('label'), check=node('input');
      check.type='checkbox';check.checked=true;
      check.disabled=true;
      label.append(check,' '+(line.name==='stage'?fields.name:line.display));
      row.appendChild(label);
    }else row.appendChild(node("p", effective ? effective.display : line.display));
    if (effective) (effective.notes || []).forEach(function (note) { row.appendChild(node("p", note)); });
    if (effective) {
      var changes = node("details"); changes.appendChild(node("summary", "Changes")); diff(changes, effective, false); row.appendChild(changes);
    }
    // Why each choice is suggested, in the owner's words; the server builds these lines.
    var reasons = line.reasons || { lines: [], usual: [] };
    var evidence = node("details");
    evidence.appendChild(node("summary", "Why this is suggested"));
    reasons.lines.forEach(function (r) {
      var parent = r.check ? row : evidence;
      parent.appendChild(node("p", (r.check ? "Check this. " : "") + r.label + ". " + r.text, r.check ? "bc-setup-check" : "bc-setup-reason"));
    });
    if (evidence.childElementCount > 1) row.appendChild(evidence);
    var defaults = reasons.usual;
    if (line.name === 'contact_field') {
      var fields = effective ? effective.fields : line.fields;
      defaults = Object.keys(CONTACT_LABELS).filter(function (key) {
        var source = (line.sources || {})[key];
        return source && source.kind === 'inferred' && !(source.evidence || []).length && contactUses(key, fields);
      }).map(function (key) { return CONTACT_LABELS[key] + ': ' + contactValue(key, fields[key]); });
    }
    if (defaults.length) {
      var usual = node("details"); usual.appendChild(node("summary", line.name === 'contact_field' ? "Defaults used" : "Other choices use the usual settings"));
      if (line.name === 'contact_field') defaults.forEach(function (text) { usual.appendChild(node("p", text)); });
      else usual.appendChild(node("p", defaults.join(", ")));
      row.appendChild(usual);
    }
    var grouped=hasGroupAccept&&groupPreview&&effective;
    if (preview && preview.error) {
      if (!grouped && preview.error !== sharedError) row.appendChild(node("p", preview.error, "bc-setup-problem"));
    }
    else if (!effective) (line.problems || []).forEach(function (p) { row.appendChild(node("p", p, "bc-setup-problem")); });
    var actions = node("div", null, "bc-setup-actions");
    actions.appendChild(button("Edit", function () { self.edit(row, card, line, effective && effective.fields); }));
    actions.appendChild(button("Leave", function () { self.mutate(card, "/changes", { revision: card.revision, changes: [{ op: "remove", id: line.id }] }); }));
    if (!this.onPage(card.page) && (this.mode === "held" || (preview && preview.error && !grouped))) {
      var link = node("a", "Open page"); link.href = view.href; actions.appendChild(link);
    }
    if (!hasGroupAccept && this.mode === "suggested" && preview && !preview.error && !preview.initial_invoice) actions.appendChild(button("Accept", function () { self.accept(card, [line.id], preview); }));
    row.appendChild(actions); return row;
  };
  Panel.prototype.mutate = async function (card, action, body) {
    if (this.busy || this.stale || this.waiting) return;
    if(action==='/accept'&&window.Blam8GuidedSetup&&window.Blam8GuidedSetup.active()&&!window.Blam8GuidedSetup.beforeApply())return;
    this.busy = true; this.disable(); ++this.generation;
    try {
      var result = await request("/concierge/setup-cards/" + encodeURIComponent(card.page) + action, body);
      this.editing = false;
      if (action === "/accept") {
        var reloading = this.onPage(card.page);
        this.onApplied(result.card, reloading);
        if (result.next_href && result.next_href.split('#')[0] !== location.pathname) {
          if (window.Blam8DeviceSync) await window.Blam8DeviceSync.flush();
          location.assign(result.next_href);
          return;
        }
        if (reloading && card.page==='crm_settings' && document.querySelector('#progress-picker[data-phase="review"]')){
          await window.Blam8ProgressPicker.refreshSaved();
        }else if (reloading) {
          window.location.reload();
          return;
        }
      }
      if(window.Blam8GuidedSetup&&window.Blam8GuidedSetup.exists())await window.Blam8GuidedSetup.changed(action==='/accept'?result.card:undefined);
      await this.load();
      this.guidedDraft=null;
    } catch (err) {
      // A lost response is uncertain, not a failed save to repeat. Keep the
      // proposed editor visible and require a fresh read before any next write.
      this.stale = true; this.fail(err.message + " Reload to check what was kept.");
      if(window.Blam8ProposalForms)window.Blam8ProposalForms.clear();
      if(this.guidedDraft&&this.guidedDraft.control.isConnected){
        this.guidedDraft.control.value=this.guidedDraft.raw;
        this.guidedDraft.control.dispatchEvent(new Event('input',{bubbles:true}));
        this.fail(err.message+' Your unsaved edit is kept on the page. Reload the card to check its result before saving.');
      }
    } finally { this.busy = false; }
  };
  Panel.prototype.accept = function (card, ids, preview) {
    this.mutate(card, "/accept", { revision: card.revision, ids: ids, settings_version: preview.settings_version, initial_invoice: preview.initial_invoice,
      continue_from: window.Blam8GuidedSetup?.active() ? window.Blam8GuidedSetup.currentStop() : undefined });
  };
  Panel.prototype.edit = function (row, card, line, effective) {
    if (this.editing || this.busy || this.stale) return;
    this.editing = true; var self = this, dirty = {}, values = Object.assign({}, effective || {}, line.fields);
    var kind = line.name === "field" ? (card.page === "booking_details" ? "intake" : "subject") : line.name;
    var editor = node("div", null, "bc-setup-editor");
    var scalar = kind === "setting" && (this.data.options.settings || {})[values.key];
    if (kind === "setting" && !scalar) { this.editing = false; this.fail("This setting cannot be edited here. Leave it and request a supported setting."); return; }
    var controls = scalar ? {value: scalar.type === "choice" ? scalar.choices : scalar.type === "dates" ? "list" : scalar.type === "timezone" ? "text" : scalar.type} : (this.data.options.controls || {})[kind];
    if (!controls) { this.editing = false; this.fail("The editor controls could not be verified. Reload the cards."); return; }
    Object.keys(controls).forEach(function (key) {
      if (kind === 'ladder' && key === 'staff_can_see' && values.who !== 'contact') return;
      var stay = (self.data.views[card.page] || {}).stay;
      if (key === "at_once" && !stay) return;
      var type = controls[key], label = node("label", scalar ? scalar.label : (kind === "contact_field" && CONTACT_LABELS[key]) || LABELS[key] || key.replace(/_/g, " ")), control;
      if (kind === "service" && stay && key === "timing") type = ["time"];
      if (kind === "service" && stay && key === "resource") type = [String(values.name || "")];
      var value = values[key], read;
      if (type === "days") {
        control = node("div", null, "bc-setup-days");
        ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].forEach(function (day) {
          var dayLabel = node("label", day), box = node("input"); box.type = "checkbox";
          box.value = day; box.checked = Array.isArray(value) && value.indexOf(day) >= 0;
          dayLabel.prepend(box); control.appendChild(dayLabel);
        });
        read = function () { return Array.from(control.querySelectorAll("input:checked")).map(function (el) { return el.value; }); };
      } else if (Array.isArray(type) || type === "boolean" || ["resources", "services", "groups"].indexOf(type) >= 0) {
        control = node("select");
        var choices = Array.isArray(type) ? type.map(String) : type === "boolean" ? ["true", "false"] : (self.data.options[type] || []).slice();
        if (type === "services") { control.multiple = true; control.size = Math.min(5, Math.max(2, choices.length)); }
        else if (choices.indexOf("") < 0) choices.unshift("");
        var actual = type === "services" ? (value || []) : value == null ? [] : [String(value)];
        actual.forEach(function (v) { if (choices.indexOf(v) < 0) choices.push(v); });
        choices.forEach(function (v) { var opt = node("option", v === "" ? "Not specified" : kind === "contact_field" ? contactValue(key, v) : CHOICES[v] || v); opt.value = v; opt.selected = actual.indexOf(v) >= 0; control.appendChild(opt); });
        read = function () { return type === "services" ? Array.from(control.selectedOptions).map(function (o) { return o.value; }) : type === "boolean" ? (control.value === "" ? null : control.value === "true") : control.value; };
      } else {
        control = node(type === "list" || type === "prose" ? "textarea" : "input");
        if (type === "number" || type === "money") { control.type = "number"; control.step = type === "money" ? "0.01" : "1"; }
        if (type === "time") control.type = "time";
        if (scalar && scalar.minimum != null) control.min = scalar.minimum;
        if (scalar && scalar.maximum != null) control.max = scalar.maximum;
        control.value = Array.isArray(value) ? value.join("\n") : value == null ? "" : String(value);
        read = function () { return type === "list" ? control.value.split("\n").map(function (s) { return s.trim(); }).filter(Boolean) : type === "number" || type === "money" ? (control.value === "" ? null : Number(control.value)) : control.value; };
      }
      if (scalar) {
        var baseRead = read;
        read = function () {
          var value = baseRead();
          if (scalar.type === "choice" && typeof scalar.choices[0] === "number" && value !== "") value = Number(value);
          return scalar.nullable && value === "" ? null : value;
        };
        if (scalar.nullable) {
          var clearLabel = node("label", "Not set"), clear = node("input"); clear.type = "checkbox";
          clear.checked = value === null; clear.dataset.clearSetting = ""; control.disabled = clear.checked;
          var valueRead = read; read = function () { return clear.checked ? null : valueRead(); };
          clear.addEventListener("change", function () { control.disabled = clear.checked; dirty[key] = read(); });
          clearLabel.prepend(clear); editor.appendChild(clearLabel);
        }
      }
      control.dataset.field = key;
      if (kind === 'service_out_of_hours' && key === 'until') {
        var timeRead = read;
        read = function () { return timeRead() || null; };
      }
      control.addEventListener("change", function () { dirty[key] = read(); });
      control.addEventListener("input", function () { dirty[key] = read(); });
      label.appendChild(control); editor.appendChild(label);
    });
    editor.appendChild(button("Keep changes", function () {
      if (!Object.keys(dirty).length) { self.editing = false; self.paint(); return; }
      var sources = {};
      Object.keys(dirty).forEach(function (key) { sources[key] = { kind: "owner_said", reference: "Owner edited this control" }; });
      self.mutate(card, "/changes", { revision: card.revision, changes: [{ op: "set", id: line.id, fields: dirty, sources: sources }] });
    }));
    editor.appendChild(button("Cancel", function () { self.editing = false; self.load(); }));
    this.disable();
    row.replaceChildren(editor); editor.querySelector("input,select,textarea").focus();
  };
  function consideredNotes(parent, card) {
    (card.considered || []).forEach(function (item) {
      var note = node("div", null, "bc-setup-considered");
      note.appendChild(node("strong", item.label + " · " + (item.state === "needs_answer" ? "Needs your answer" : "Left unchanged")));
      note.appendChild(node("p", "Assistant note; no setting changed."));
      if (item.state === "needs_answer") note.appendChild(node("p", item.question));
      parent.appendChild(note);
    });
  }
  Panel.prototype.history = function () {
    var self = this;
    var expanded = new Set();
    this.msgs.querySelectorAll(".bc-setup-applied").forEach(function (el) {
      if (el.open) expanded.add(el.dataset.cardId);
      el.remove();
    });
    this.data.cards.forEach(function (card) {
      var applied = card.lines.filter(function (line) { return line.status === "applied"; });
      var view = self.data.views[card.page];
      if (!view) return;
      var record = node("details", null, "bc-setup-applied");
      record.dataset.cardId = card.id;
      record.open = expanded.has(card.id);
      var stamp = applied.length ? new Date(applied[applied.length - 1].applied_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
      record.appendChild(node("summary", view.label + (applied.length ? " · applied " + stamp + " · " + applied.length + " lines" : " · setup record") + ((card.considered || []).length ? " · " + card.considered.length + " considered" : "")));
      var content = node("div"); record.appendChild(content);
      card.lines.forEach(function (line) {
        if (line.status === 'held' || line.status === 'proposed') {
          content.appendChild(node('p', 'Pending review: ' + (line.fields.label || line.display)));
        } else if (line.status !== 'applied') {
          content.appendChild(node('p', line.display + ' (' + line.status + ')'));
        }
      });
      if (!card.lines.length && !(card.considered || []).length) {
        content.appendChild(node('p', 'No current suggestions.'));
      }
      consideredNotes(content, card);
      applied.forEach(function (line) { content.appendChild(node("p", line.display)); });
      var before, loaded = false, more = button("Earlier records", async function () {
        more.disabled = true;
        try {
          var result = await request("/concierge/setup-cards/" + card.page + "/history" + (before ? "?before=" + before : ""));
          result.revisions.forEach(function (r) {
            if ((r.card.considered || []).length) {
              var notes = node("details"); notes.appendChild(node("summary", "Considered " + new Date(r.card.updated_at).toLocaleString()));
              consideredNotes(notes, r.card); content.appendChild(notes);
            }
            if (!r.card.last_action || r.card.last_action.kind !== "accept") return;
            var detail = node("details"); detail.appendChild(node("summary", "Applied " + new Date(r.card.updated_at).toLocaleString()));
            r.card.last_action.changes.forEach(function (change) { diff(detail, change); });
            content.appendChild(detail);
          });
          before = result.before; more.hidden = !before; loaded = true;
        } catch (err) { self.fail(err.message); } finally { more.disabled = false; }
      });
      content.appendChild(more);
      record.addEventListener("toggle", function () { if (record.open && !loaded) more.click(); });
      self.msgs.appendChild(record);
    });
  };
  // A browser warning supplements server-side revision checks; it is not a lock.
  var FORM_PATHS = {
    diary: ["/app/settings/scheduling", "/app/diary/settings/automation"], intake: ["/app/diary/intake"],
    dependants: ["/app/diary/dependants"], invoices: ["/app/invoices/settings", "/app/payments/methods"],
    stages: ["/app/crm/settings"], fields: ["/app/crm/fields"], knowledge: ["/app/knowledge"]
  };
  var AFFECTED = {
    diary_settings: ["diary", "intake", "dependants", "invoices"],
    booking_details: ["diary", "intake", "fields"], dependants: ["diary", "dependants", "fields"],
    invoice_settings: ["invoices"], packages: ["invoices"],
    crm_settings: ["stages", "diary"], crm_fields: ["fields", "intake"], knowledge: ["knowledge"]
  };
  function formGroup(form) {
    if (!form || form.tagName !== "FORM" || form.method.toLowerCase() !== "post") return null;
    var url = new URL(form.action, window.location.href);
    if (url.origin !== window.location.origin) return null;
    return Object.keys(FORM_PATHS).find(function (group) {
      return FORM_PATHS[group].some(function (path) { return url.pathname === path || url.pathname.indexOf(path + "/") === 0; });
    });
  }
  function FormGuard(scope) {
    var self = this;
    this.scope = scope; this.prefix = "blam8_setup_forms:" + scope + ":";
    this.seen = {}; this.blocked = {}; this.started = performance.timeOrigin || Date.now();
    this.storage = false; this.channel = null;
    if (scope) {
      try { var probe = this.prefix + "probe"; localStorage.setItem(probe, "1"); localStorage.removeItem(probe); this.storage = true; } catch (_) {}
      try { if (window.BroadcastChannel) this.channel = new BroadcastChannel(this.prefix); } catch (_) {}
    }
    if (this.channel) this.channel.onmessage = function (event) { self.receive(event.data); };
    window.addEventListener("storage", function (event) {
      if (!event.key || event.key.indexOf(self.prefix) !== 0 || !event.newValue) return;
      try { self.receive(JSON.parse(event.newValue)); } catch (_) {}
    });
    this.check(true);
    if (!scope || (!this.storage && !this.channel)) Object.keys(FORM_PATHS).forEach(function (group) { self.blocked[group] = true; });
    window.addEventListener("submit", function (event) {
      self.check(false);
      var group = formGroup(event.target);
      if (!group || !self.blocked[group]) return;
      event.preventDefault(); event.stopImmediatePropagation(); self.decorate();
      var notice = event.target.querySelector("[data-setup-reload]");
      if (notice) notice.scrollIntoView({block: "nearest"});
    }, true);
    window.addEventListener("focus", function () { self.check(false); self.decorate(); });
    window.addEventListener("pageshow", function () { self.check(false); self.decorate(); });
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { self.check(false); self.decorate(); } });
    this.observer = new MutationObserver(function () { self.decorate(); });
    this.observer.observe(document.body, {childList: true, subtree: true});
    this.decorate();
  }
  FormGuard.prototype.check = function (initial) {
    if (!this.storage) return;
    var self = this;
    Object.keys(AFFECTED).forEach(function (page) {
      try {
        var value = JSON.parse(localStorage.getItem(self.prefix + page) || "null");
        if (!value) return;
        if (!initial && self.seen[page] === value.token) return;
        self.seen[page] = value.token;
        if (!initial || value.at >= self.started) self.receive(value);
      } catch (_) {
        // A previously readable verification channel is now uncertain.
        Object.keys(FORM_PATHS).forEach(function (group) { self.blocked[group] = true; });
      }
    });
  };
  FormGuard.prototype.receive = function (value) {
    if (!value || value.scope !== this.scope || !Object.prototype.hasOwnProperty.call(AFFECTED, value.page)
        || typeof value.token !== "string" || typeof value.at !== "number") return;
    this.seen[value.page] = value.token;
    var self = this;
    AFFECTED[value.page].forEach(function (group) { self.blocked[group] = true; });
    this.decorate();
    // A visible second Diary can receive a save without a visibility change.
    // Ask device sync to verify the revision. Its normal dirty/conflict checks
    // protect work in progress and only a server refresh receipt can reload it.
    if (value.page === "diary_settings" && location.pathname === "/app/diary/settings") {
      window.dispatchEvent(new Event("blam8:device-sync"));
    }
  };
  FormGuard.prototype.notify = function (card, reloading) {
    if (!card || !Object.prototype.hasOwnProperty.call(AFFECTED, card.page)) return;
    var value = {scope: this.scope, page: card.page, at: Date.now(), token: String(Date.now()) + ":" + Math.random()};
    // The saving page is already refreshing from the confirmed write.
    if (reloading) this.seen[card.page] = value.token;
    else this.receive(value);
    try { if (this.storage) localStorage.setItem(this.prefix + card.page, JSON.stringify(value)); } catch (_) {}
    try { if (this.channel) this.channel.postMessage(value); } catch (_) {}
  };
  FormGuard.prototype.decorate = function () {
    var self = this;
    document.querySelectorAll("form").forEach(function (form) {
      var group = formGroup(form);
      if (!group || !self.blocked[group] || form.querySelector("[data-setup-reload]")) return;
      var notice = node("div", "A setup change may have updated these settings. Reload before saving this form; reloading discards unsaved form edits. ", "bc-setup-error");
      notice.setAttribute("data-setup-reload", ""); notice.setAttribute("role", "status");
      notice.appendChild(button("Reload page", function () { window.location.reload(); }));
      form.prepend(notice);
    });
  };
  window.Blam8SetupCards = { Panel: Panel, request: request, FormGuard: FormGuard };
})();
