# The process behind the `r` tool: one long-lived R session whose variables survive from step to step (P1-2).
# Base R only: no package has to be installed, and nothing is added to the researcher's R library.
#
# Started by biomni_ui/tools/pykernel.py as:  Rscript --vanilla rkernel_server.R
# Protocol, one request per line on stdin:   <id> TAB <path of a UTF-8 file that holds the code>
#                                            <id> TAB :vars          (list the variables)
# One JSON line per request on stdout:       {"id":N,"out":"...","err":"...","secs":S}
# What the code prints is captured, so it can never corrupt the protocol. Non-ASCII text is written as \uXXXX escapes, so the
# result does not depend on the console code page. When the parent goes away the pipe closes and the process ends.

options(encoding = "UTF-8", warn = 1, width = 100)

# A step may not end the session: the parent would report the variables as gone. Attached, so `ls()` shows only the researcher's variables.
attach(list(quit = function(...) stop("quit() was ignored; the R session stays open."),
            q = function(...) stop("q() was ignored; the R session stays open.")), name = "biomni_guard", warn.conflicts = FALSE)

local({
MAX_CHARS <- 200000L

json_str <- function(s) {
  s <- paste(as.character(s), collapse = "\n")
  s <- iconv(enc2utf8(s), "UTF-8", "UTF-8", sub = "?")
  if (is.na(s)) s <- ""
  if (nchar(s, type = "chars") > MAX_CHARS) {
    keep <- MAX_CHARS %/% 2L
    s <- paste0(substr(s, 1L, keep), "\n... (output cut here) ...\n", substr(s, nchar(s) - keep + 1L, nchar(s)))
  }
  cps <- utf8ToInt(s)
  if (length(cps) == 0L) return("\"\"")
  parts <- vapply(cps, function(cp) {
    if (cp == 34L) "\\\""
    else if (cp == 92L) "\\\\"
    else if (cp == 10L) "\\n"
    else if (cp == 13L) "\\r"
    else if (cp == 9L) "\\t"
    else if (cp < 32L) sprintf("\\u%04x", cp)
    else if (cp < 127L) intToUtf8(cp)
    else if (cp > 65535L) {
      v <- cp - 65536L
      sprintf("\\u%04x\\u%04x", 55296L + bitwShiftR(v, 10L), 56320L + bitwAnd(v, 1023L))
    } else sprintf("\\u%04x", cp)
  }, character(1))
  paste0("\"", paste(parts, collapse = ""), "\"")
}

run_code <- function(code) {
  buf <- character()
  messages <- character()
  tc <- textConnection("buf", open = "w", local = TRUE)
  sink(tc)
  failure <- tryCatch({
    withCallingHandlers({
      exprs <- parse(text = code, keep.source = FALSE, encoding = "UTF-8")
      for (e in exprs) {
        r <- withVisible(eval(e, envir = globalenv()))
        if (r$visible) print(r$value)
      }
    },
    message = function(m) {
      messages <<- c(messages, sub("\n$", "", conditionMessage(m)))
      invokeRestart("muffleMessage")
    },
    warning = function(w) {
      messages <<- c(messages, paste0("Warning: ", conditionMessage(w)))
      invokeRestart("muffleWarning")
    })
    NULL
  }, error = function(e) paste0("Error: ", conditionMessage(e)),
  finally = {
    sink()
    close(tc)
  })
  list(out = paste(buf, collapse = "\n"), err = paste(c(messages, failure), collapse = "\n"))
}

vars_listing <- function() {
  nm <- ls(envir = globalenv())
  if (length(nm) == 0L) return("")
  rows <- vapply(nm, function(n) {
    x <- get(n, envir = globalenv())
    d <- dim(x)
    size <- if (!is.null(d)) paste(d, collapse = "x") else as.character(length(x))
    paste(n, class(x)[1], size, sep = "\t")
  }, character(1))
  paste(unname(rows), collapse = "\n")
}

con <- file("stdin", open = "r")
cat("{\"ready\":true}\n")
flush(stdout())
repeat {
  line <- readLines(con, n = 1L, encoding = "UTF-8")
  if (length(line) == 0L) break
  if (!nzchar(trimws(line))) next
  fields <- strsplit(line, "\t", fixed = TRUE)[[1]]
  id <- fields[1]
  arg <- if (length(fields) > 1L) fields[2] else ""
  t0 <- Sys.time()
  if (identical(arg, ":vars")) {
    res <- list(out = vars_listing(), err = "")
  } else {
    code <- tryCatch(paste(readLines(arg, warn = FALSE, encoding = "UTF-8"), collapse = "\n"), error = function(e) NA_character_)
    res <- if (is.na(code)) list(out = "", err = "Error: the code file could not be read.") else run_code(code)
  }
  secs <- as.numeric(difftime(Sys.time(), t0, units = "secs"))
  cat(sprintf("{\"id\":%s,\"out\":%s,\"err\":%s,\"secs\":%.2f}\n", id, json_str(res$out), json_str(res$err), secs))
  flush(stdout())
}
})
