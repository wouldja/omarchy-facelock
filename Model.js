function parseJson(text) {
  try {
    var parsed = JSON.parse(String(text || ""))
    return parsed && typeof parsed === "object" ? parsed : null
  } catch (e) {
    return null
  }
}

function pad(value) {
  return value < 10 ? "0" + value : String(value)
}

function suggestLabel(date) {
  var when = date instanceof Date ? date : new Date()
  return when.getFullYear() + "-" + pad(when.getMonth() + 1) + "-" + pad(when.getDate())
    + "-" + pad(when.getHours()) + pad(when.getMinutes())
}

function formatWhen(unix) {
  var n = Number(unix)
  if (!isFinite(n) || n <= 0) return ""
  var when = new Date(n * 1000)
  return when.getFullYear() + "-" + pad(when.getMonth() + 1) + "-" + pad(when.getDate())
}

function enrollmentText(name, info) {
  var who = name || "This account"
  if (!info || info.ok === false) return who
  var count = Number(info.models)
  if (!isFinite(count) || count < 0) count = 0
  if (!info.enrolled || count === 0) return who + " is not enrolled"
  if (count === 1) return who + " has 1 face"
  return who + " has " + count + " faces"
}

function addButtonText(info) {
  if (info && info.enrolled && Number(info.models) > 0) return "Add face"
  return "Enroll user"
}

function labelReplaces(label, models) {
  if (!label || !models) return false
  for (var i = 0; i < models.length; i++) {
    if (models[i] && models[i].label === label) return true
  }
  return false
}

function userNames(users) {
  var names = []
  if (!users) return names
  for (var i = 0; i < users.length; i++) {
    if (users[i] && users[i].name) names.push(String(users[i].name))
  }
  return names
}
