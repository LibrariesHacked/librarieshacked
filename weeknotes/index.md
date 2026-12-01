---
title: Weeknotes
permalink: /weeknotes/
---

Short, informal notes from Libraries Hacked.

{% assign notes = site.weeknotes | sort: "date" | reverse %}
{% if notes.size > 0 %}
<ul class="weeknotes-list">
  {% for note in notes %}
    <li class="weeknotes-list-item">
      <time class="weeknote-list-date" datetime="{{ note.date | date_to_xmlschema }}">{{ note.date | date: "%-d %B %Y" }}</time>
      <a class="weeknote-list-title" href="{{ note.url | relative_url }}">{{ note.title }}</a>
    </li>
  {% endfor %}
</ul>
{% else %}
<p>No Weeknotes published yet.</p>
{% endif %}

<p class="weeknotes-feed-note">
  Subscribe via <a href="{{ '/weeknotes/feed.xml' | relative_url }}">Weeknotes RSS</a> or join <a href="{{ '/#the-100' | relative_url }}">The 100</a>.
</p>
