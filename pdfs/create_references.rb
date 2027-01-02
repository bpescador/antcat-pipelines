# frozen_string_literal: true

# create_references.rb -- add new article references to AntCat from a checked list, with the code of the site's own
# reference form (ReferenceForm), so authors, journal, caches, search and the duplicate test are the same.
#
# Why (Brian, 1 Jan 2027): the search for papers AntCat lacks finds dozens per year; one by one through the form is
# too slow.
#
# Run by pdfs/run_reference_create.sh (staging, dump, check, first, ten, the rest). Env:
#   REF_DIR  folder below /app with refs.json (array: key, authors, year, stated_year, date, title, journal,
#            series_volume_issue, pagination, doi) and new_names.json ({"authors": [...], "journals": [...]}): every
#            author name or journal that AntCat does not have yet must be listed there. A name that is neither in
#            AntCat nor listed rejects the row: this catches misspelled names before they become new authors.
#   MODE     check (default; writes nothing) | write
#   ONLY     keys, comma separated
#   SUMMARY  edit summary
#   ANY_NEW  1 = new names need not be listed. For staging only: its data are older than production's.
# A reference whose DOI AntCat has, or that the form's own duplicate test matches, is held, never written.
# The run stops at the first error. Edits: AntCatBot, automated_edit, one request_uuid, one `create` activity each.
# Rollback: the dump, or delete the references named in the log (references_write_<uuid>.tsv) while nothing cites them.

require 'json'

MODE = ENV.fetch('MODE', 'check')
abort 'MODE must be check or write' unless %w[check write].include?(MODE)
DIR = Rails.root.join(ENV.fetch('REF_DIR'))
ONLY = ENV['ONLY'].to_s.split(',').map(&:strip).reject(&:empty?)
SUMMARY = ENV.fetch('SUMMARY')
ANY_NEW = ENV['ANY_NEW'] == '1'
FIELDS = %w[year stated_year date title series_volume_issue pagination doi].freeze

bot = User.find_by!(name: 'AntCatBot')
uuid = SecureRandom.uuid
RequestStore.store[:current_request_uuid] = uuid
PaperTrail.request.whodunnit = bot.id.to_s

rows = JSON.parse(File.read(DIR.join('refs.json')))
allowed = JSON.parse(File.read(DIR.join('new_names.json')))
abort 'a key or DOI occurs twice' if %w[key doi].any? { |f| (v = rows.map { |r| r[f].to_s.downcase }).uniq.size != v.size }
abort 'a row without a DOI' if rows.any? { |r| r['doi'].to_s.strip.empty? }
rows = rows.select { |r| ONLY.include?(r['key']) } if ONLY.any?
abort 'no rows to do' if rows.empty?
puts "MODE=#{MODE} request_uuid=#{uuid} rows=#{rows.size}"

new_authors = []
new_journals = []
test_row = lambda do |row|
  if (same = Reference.where('LOWER(doi) = ?', row['doi'].downcase).first)
    return ['held', "AntCat has this DOI: reference #{same.id}"]
  end

  names = Authors::FindOrInitializeNamesFromString[row['authors']]
  bad = names.reject(&:valid?)
  return ['rejected', "author name: #{bad.map { |n| "#{n.name} (#{n.errors.full_messages.to_sentence})" }.join('; ')}"] if bad.any?

  unknown = names.select(&:new_record?).map(&:name)
  new_authors.concat(unknown)
  unlisted = unknown - allowed.fetch('authors')
  return ['rejected', "new author not in the list: #{unlisted.join('; ')}"] if unlisted.any? && !ANY_NEW

  journal = Journal.where(name: row['journal']).find { |j| j.name == row['journal'] }
  if journal.nil?
    near = Journal.find_by(name: row['journal'])
    return ['rejected', "journal differs only in case or accents: #{near.name}"] if near
    return ['rejected', "new journal not in the list: #{row['journal']}"] unless ANY_NEW || allowed.fetch('journals').include?(row['journal'])
    new_journals << row['journal']
    journal = Journal.new(name: row['journal'])
  end

  trial = ArticleReference.new(FIELDS.to_h { |f| [f, row[f].presence] })
  trial.journal = journal
  trial.author_names = names
  return ['rejected', trial.errors.full_messages.to_sentence] unless trial.valid?

  duplicates = References::FindDuplicates[trial]
  return ['held', "may be reference #{duplicates.map { |d| d[:match].id }.join(', ')}"] if duplicates.any?

  ['would_write', "#{names.size} authors, #{unknown.size} new"]
end

write_row = lambda do |row|
  reference = ArticleReference.new
  params = FIELDS.to_h { |f| [f.to_sym, row[f].presence] }.
    merge(author_names_string: row['authors'], journal_name: row['journal'])
  form = ReferenceForm.new(reference, params)
  unless form.save
    form.collect_errors
    return ['error', form.errors.full_messages.to_sentence]
  end
  reference.create_activity(Activity::CREATE, bot, edit_summary: SUMMARY).update_columns(automated_edit: true)
  saved = Reference.find(reference.id)
  wrong = FIELDS.reject { |f| saved.public_send(f).to_s.delete('-') == row[f].to_s.delete('-') }
  wrong << 'authors' unless saved.author_names.map(&:name).join('; ') == row['authors']
  wrong << 'journal' unless saved.journal.name == row['journal']
  return ['error', "reference #{saved.id} reads back differently: #{wrong.join(', ')}"] if wrong.any?

  ['written', "reference #{saved.id}"]
end

counts = Hash.new(0)
log_path = DIR.join("references_#{MODE}_#{uuid}.tsv")
File.open(log_path, 'w') do |log|
  log.puts %w[result key detail doi].join("\t")
  rows.each do |row|
    result, detail =
      begin
        result, detail = test_row.call(row)
        result, detail = write_row.call(row) if result == 'would_write' && MODE == 'write'
        [result, detail]
      rescue StandardError => e
        ['error', "#{e.class}: #{e.message}".tr("\t\n", '  ')[0, 300]]
      end
    counts[result] += 1
    line = [result, row['key'], detail, row['doi']].join("\t")
    log.puts line
    puts "  #{line}"
    if result == 'error'
      puts 'STOPPED at the first error; nothing further was done'
      break
    end
  end
end
puts "new authors: #{new_authors.uniq.size}; new journals: #{new_journals.uniq.size}"
puts "totals: #{counts.sort.map { |k, v| "#{k}=#{v}" }.join(' ')}"
puts "log=#{log_path.basename} request_uuid=#{uuid}"
