# frozen_string_literal: true
#
# attach_reference_pdfs.rb -- put PDF files on AntCat references that have no document, the way the reference
# form does (a ReferenceDocument with the file, stored on S3 by the model), from a folder and its manifest.
#
# Why (Brian, 7 Dec 2026): 5,800 references have no PDF on AntCat; several hundred are in the AntWiki PDF
# collection. Each file is confirmed by its own text first (confirm_antwiki_matches.py); this loads the confirmed
# ones. One by one through the site form is too slow and stops at 10 MB through the agent's browser.
#
# Run by pdfs/run_pdf_upload.sh (dump, check, canary, ten, the rest). Env:
#   PDF_DIR  folder below /app with manifest.tsv (reference_id, file_name, md5, bytes; one header line) and the files.
#            A fifth column, access, may say who can open the PDF: always_free (the paper states an open licence),
#            always_sign_in, or by_age; empty or no column = AntCat's default, by_age (28 Dec 2026).
#   MODE     check (default; writes nothing) | write
#   ONLY     reference ids, comma separated: only these rows (canary, batch)
#   FILES    skip = do not look at the files (staging has none: it only proves the script runs)
#   SUMMARY  edit summary of the activity
# A reference that already has a document (a file or a link) is held, never changed. A file must be the size and
# md5 of the manifest and start with %PDF-. After each write the stored object's size is read back from S3.
# The run stops at the first error or size mismatch. Old S3 objects are never touched.
# Edits: AntCatBot, automated_edit, one request_uuid; one `update` activity on the reference per PDF, as the form makes.
# Rollback: the dump taken before the run, or delete the reference_documents rows named in the log
# (attach_write_<uuid>.tsv); the S3 objects they point to can stay.

require 'digest'

MODE = ENV.fetch('MODE', 'check')
abort 'MODE must be check or write' unless %w[check write].include?(MODE)
DIR = Rails.root.join(ENV.fetch('PDF_DIR'))
ONLY = ENV['ONLY'].to_s.split(',').map(&:strip).reject(&:empty?)
SKIP_FILES = ENV['FILES'] == 'skip'
abort 'FILES=skip is for MODE=check only' if SKIP_FILES && MODE == 'write'
SUMMARY = ENV.fetch('SUMMARY')
NAME_OK = /\A[a-z0-9][a-z0-9_-]*\.pdf\z/

bot = User.find_by!(name: 'AntCatBot')
uuid = SecureRandom.uuid
RequestStore.store[:current_request_uuid] = uuid
PaperTrail.request.whodunnit = bot.id.to_s

rows = File.readlines(DIR.join('manifest.tsv'), chomp: true).drop(1).reject(&:empty?).map { |l| l.split("\t") }
rows = rows.select { |r| ONLY.include?(r[0]) } if ONLY.any?
abort 'no rows to do' if rows.empty?
abort 'a reference id occurs twice in the manifest' if rows.map(&:first).uniq.size != rows.size
puts "MODE=#{MODE} request_uuid=#{uuid} rows=#{rows.size} dir=#{DIR} " \
     "S3 configured=#{References::DocumentStorage.configured?} bucket=#{Settings.s3 && Settings.s3[:bucket]}"

counts = Hash.new(0)
log_path = DIR.join("attach_#{MODE}_#{uuid}.tsv")
File.open(log_path, 'w') do |log|
  log.puts %w[result reference_id file detail].join("\t")
  rows.each do |rid, name, md5, bytes, access|
    access = access.to_s.strip
    result, detail =
      begin
        ref = Reference.find_by(id: rid)
        path = DIR.join(name.to_s)
        if ref.nil?
          ['rejected', 'no such reference']
        elsif ref.document
          ['held', "has a document already: #{ref.document.file_file_name.presence || ref.document.url}"]
        elsif !NAME_OK.match?(name.to_s)
          ['rejected', 'file name']
        elsif access != '' && !ReferenceDocument::ACCESS_LABELS.key?(access)
          ['rejected', "access #{access}"]
        elsif SKIP_FILES
          ['would_write', 'files not looked at here']
        elsif !File.file?(path)
          ['rejected', 'file missing']
        elsif File.size(path) != bytes.to_i
          ['rejected', "size #{File.size(path)}, manifest #{bytes}"]
        elsif Digest::MD5.file(path).hexdigest != md5
          ['rejected', 'md5 differs from the manifest']
        elsif File.binread(path, 5) != '%PDF-'
          ['rejected', 'not a PDF']
        elsif MODE == 'check'
          ['would_write', "#{bytes} bytes#{", #{access}" if access != ''}"]
        else
          document = ReferenceDocument.new(reference: ref)
          document.access = access if access != ''
          File.open(path, 'rb') do |io|
            document.file = io
            document.save!
          end
          ref.create_activity(Activity::UPDATE, bot, edit_summary: SUMMARY).update_columns(automated_edit: true)
          key = "#{document.id}/#{document.file_file_name}"
          stored = References::DocumentStorage.client.head_object(bucket: Settings.s3[:bucket], key: key).content_length
          if stored == bytes.to_i
            ['written', "document #{document.id} #{document.file_file_name}, #{stored} bytes in storage"]
          else
            ['size_mismatch', "document #{document.id}: #{stored} bytes in storage, file #{bytes}"]
          end
        end
      rescue StandardError => e
        ['error', "#{e.class}: #{e.message}".tr("\t\n", '  ')[0, 300]]
      end
    counts[result] += 1
    log.puts [result, rid, name, detail].join("\t")
    puts "  #{result}\t#{rid}\t#{name}\t#{detail}" unless %w[would_write written].include?(result) && rows.size > 30
    if %w[error size_mismatch].include?(result)
      puts 'STOPPED at the first error; nothing further was done'
      break
    end
  end
end
puts "totals: #{counts.sort.map { |k, v| "#{k}=#{v}" }.join(' ')}"
puts "log=#{log_path.basename} request_uuid=#{uuid}"
