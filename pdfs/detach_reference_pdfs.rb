# frozen_string_literal: true
#
# detach_reference_pdfs.rb -- take a PDF off an AntCat reference again: delete the ReferenceDocument rows named in
# a manifest, and nothing else. The stored S3 objects stay (AntCat never deletes them).
#
# Why (7 Dec 2026): 11 of the 210 PDFs of upload set antwiki1 were on the wrong reference or were only part of
# the work (a same-titled twin paper; an extract on a whole book). They are removed the way they were added.
#
# Run by pdfs/run_pdf_detach.sh (dump, check, one, the rest). Env:
#   PDF_DIR  folder below /app with manifest.tsv (reference_id, file_name, document_id; one header line)
#   MODE     check (default; writes nothing) | write
#   ONLY     reference ids, comma separated: only these rows
#   SUMMARY  edit summary of the activity
# A row is done only if the reference's document has exactly that id AND that file name; anything else is
# rejected and nothing is deleted for it. Edits: AntCatBot, automated_edit, one request_uuid; one `update`
# activity on the reference per PDF removed. Rollback: the dump, or attach the file again.

MODE = ENV.fetch('MODE', 'check')
abort 'MODE must be check or write' unless %w[check write].include?(MODE)
DIR = Rails.root.join(ENV.fetch('PDF_DIR'))
ONLY = ENV['ONLY'].to_s.split(',').map(&:strip).reject(&:empty?)
SUMMARY = ENV.fetch('SUMMARY')

bot = User.find_by!(name: 'AntCatBot')
uuid = SecureRandom.uuid
RequestStore.store[:current_request_uuid] = uuid
PaperTrail.request.whodunnit = bot.id.to_s

rows = File.readlines(DIR.join('manifest.tsv'), chomp: true).drop(1).reject(&:empty?).map { |l| l.split("\t") }
rows = rows.select { |r| ONLY.include?(r[0]) } if ONLY.any?
abort 'no rows to do' if rows.empty?
puts "MODE=#{MODE} request_uuid=#{uuid} rows=#{rows.size} dir=#{DIR}"

counts = Hash.new(0)
log_path = DIR.join("detach_#{MODE}_#{uuid}.tsv")
File.open(log_path, 'w') do |log|
  log.puts %w[result reference_id file detail].join("\t")
  rows.each do |rid, name, document_id|
    result, detail =
      begin
        ref = Reference.find_by(id: rid)
        document = ref&.document
        if ref.nil?
          ['rejected', 'no such reference']
        elsif document.nil?
          ['held', 'the reference has no document (already removed)']
        elsif document.id.to_s != document_id.to_s ||
              (name.start_with?('url:') ? (document.file_file_name.present? || document.url.to_s != name.delete_prefix('url:')) : document.file_file_name != name)
          # A link-only document (no file, only a url) is named in the manifest as url:<its url> (18 Dec 2026).
          ['rejected', "the reference's document is #{document.id} #{document.file_file_name.presence || "url:#{document.url}"}, not the one named"]
        elsif MODE == 'check'
          ['would_remove', "document #{document.id} #{document.file_file_name}"]
        else
          document.destroy!
          ref.create_activity(Activity::UPDATE, bot, edit_summary: SUMMARY).update_columns(automated_edit: true)
          gone = ReferenceDocument.where(id: document_id).none? && Reference.find(rid).document.nil?
          gone ? ['removed', "document #{document_id} #{name}"] : ['error', "document #{document_id} is still there"]
        end
      rescue StandardError => e
        ['error', "#{e.class}: #{e.message}".tr("\t\n", '  ')[0, 300]]
      end
    counts[result] += 1
    log.puts [result, rid, name, detail].join("\t")
    puts "  #{result}\t#{rid}\t#{name}\t#{detail}"
    if result == 'error'
      puts 'STOPPED at the first error; nothing further was done'
      break
    end
  end
end
puts "totals: #{counts.sort.map { |k, v| "#{k}=#{v}" }.join(' ')}"
puts "log=#{log_path.basename} request_uuid=#{uuid}"
