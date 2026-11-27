
// Add a <div class="cls">text</div> to parent.  Uses textContent, so
// nothing from the API or the user is ever interpreted as HTML.
addLine = function(parent, cls, text) {
    const line = document.createElement('div');
    line.className = cls;
    line.textContent = text;
    parent.appendChild(line);
}

showMessage = function(cls, text) {
    const div = document.getElementById('weather-div');
    div.replaceChildren();
    addLine(div, cls, text);
}

update = function(data) {

    const left = document.createElement('div');
    left.className = 'left-div';
    addLine(left, 'weather-city', data.name);
    addLine(left, 'weather-text', data.weather?.[0]?.description ?? '');
    addLine(left, 'weather-cur-temp', `${data.main.temp} K`);
    addLine(left, 'weather-feels-like', `Feels like ${data.main.feels_like} K`);

    const right = document.createElement('div');
    right.className = 'right-div';
    addLine(right, 'weather-min-temp', `Minimum temperature ${data.main.temp_min} K`);
    addLine(right, 'weather-max-temp', `Maximum temperature ${data.main.temp_max} K`);
    addLine(right, 'weather-humidity', `Humidity ${data.main.humidity} %`);
    addLine(right, 'weather-pressure', `Barometric pressure ${data.main.pressure} hPa`);

    document.getElementById('weather-div').replaceChildren(left, right);
}

lookup = function() {
    // Show waiting message.
    showMessage('waiting', 'Searching ...');

    // First dig the location out of the input widget.
    const place = document.getElementById('city-input').value;

    // Request weather data.  Encode the place so '/', '?', '#' and '%'
    // are sent as part of the name.
    fetch('/weather/' + encodeURIComponent(place))
        .then((response) => {
            if (!response.ok) {
                const err = new Error(`HTTP error: ${response.status}`);
                err.status = response.status;
                throw err;
            }
            return response.json();
        })
        .then((json) => update(json))
        .catch((err) => {
            let message;
            if (err.status === 404) {
                message = `Error: unable to find weather for location '${place}'`;
            } else if (err.status === 429 || err.status === 503) {
                message = 'Too many requests: please try again in a minute';
            } else {
                message = 'Error: the weather service is unavailable, please try again later';
            }
            showMessage('error', message);
            console.error(`Fetch problem: ${err.message}`);
        });
}

init = function() {

    // Trap 'Enter' keypress in search bar.
    let input = document.getElementById('city-input');
    input.addEventListener("keyup", (event) => {
        if (event.key === 'Enter') {
            lookup();
        }
    })
}
