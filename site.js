(function() {
    'use strict';

    const form = document.getElementById('search');
    const input = document.getElementById('city-input');
    const sections = {
        empty: document.getElementById('empty'),
        loading: document.getElementById('loading'),
        result: document.getElementById('result'),
        message: document.getElementById('message'),
    };
    const DEFAULT_TITLE = document.title;

    // Each search gets a number; replies to older searches are ignored, so a
    // slow reply can't replace a newer one.
    let latestSearch = 0;

    function show(name) {
        for (const [key, section] of Object.entries(sections)) {
            section.hidden = key !== name;
        }
    }

    // Fill a [data-field] element.  textContent only: nothing from the API
    // or the user is ever interpreted as HTML.
    function setField(name, value) {
        const text = (value === undefined || value === null || value === '') ? '–' : String(value);
        sections.result.querySelector(`[data-field="${name}"]`).textContent = text;
    }

    function showResult(data) {
        const main = data.main || {};
        setField('name', data.name);
        sections.result.querySelector('[data-field="country"]').textContent = data.sys?.country ?? '';
        setField('desc', data.weather?.[0]?.description);
        setField('temp', main.temp);
        setField('feels', main.feels_like);
        setField('min', main.temp_min);
        setField('max', main.temp_max);
        setField('humidity', main.humidity);
        setField('pressure', main.pressure);
        setField('wind', typeof data.wind?.speed === 'number' ? data.wind.speed.toFixed(1) : null);
        setField('clouds', data.clouds?.all);

        // Place the marker on the min-max bar.
        const range = document.getElementById('range');
        const { temp, temp_min: min, temp_max: max } = main;
        if ([temp, min, max].every((v) => typeof v === 'number')) {
            const fraction = max > min ? (temp - min) / (max - min) : 0.5;
            const percent = Math.min(100, Math.max(0, fraction * 100));
            document.getElementById('range-marker').style.left = `${percent}%`;
            range.setAttribute('aria-label', `Today's range: ${min} K to ${max} K`);
            range.hidden = false;
        } else {
            range.hidden = true;
        }

        document.title = `${data.name}: ${main.temp} K · ${DEFAULT_TITLE}`;
        show('result');
    }

    function showMessage(kind, title, text) {
        sections.message.className = `card message ${kind}`;
        document.getElementById('message-title').textContent = title;
        document.getElementById('message-text').textContent = text;
        document.title = DEFAULT_TITLE;
        show('message');
    }

    function showError(status, place) {
        if (status === 404) {
            showMessage('error', `No weather found for “${place}”`,
                        'Check the spelling, or add a country code, like “Toowoomba, AU”.');
        } else if (status === 429 || status === 503) {
            showMessage('warn', 'Too many searches', 'Please wait a minute and try again.');
        } else {
            showMessage('warn', 'Weather service unavailable', 'Please try again in a few minutes.');
        }
    }

    function lookup(place) {
        place = place.trim();
        if (!place) {
            input.focus();
            return;
        }
        const search = ++latestSearch;
        show('loading');

        // On touch screens, put the keyboard away so the result is visible.
        if (window.matchMedia('(pointer: coarse)').matches) {
            input.blur();
        }

        // Encode the place so '/', '?', '#' and '%' are sent as part of the name.
        fetch('/weather/' + encodeURIComponent(place))
            .then((response) => {
                if (!response.ok) {
                    const err = new Error(`HTTP error: ${response.status}`);
                    err.status = response.status;
                    throw err;
                }
                return response.json();
            })
            .then((data) => {
                if (search === latestSearch) {
                    showResult(data);
                }
            })
            .catch((err) => {
                if (search === latestSearch) {
                    showError(err.status, place);
                }
                console.error(`Fetch problem: ${err.message}`);
            });
    }

    form.addEventListener('submit', (event) => {
        event.preventDefault();
        lookup(input.value);
    });

    for (const chip of document.querySelectorAll('.chip')) {
        chip.addEventListener('click', () => {
            input.value = chip.textContent;
            lookup(chip.textContent);
        });
    }
})();
